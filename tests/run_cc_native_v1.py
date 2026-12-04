"""Package a native frozen model and run one audited tune vector through v1 RTL."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
from uuid import uuid4

from run_rtl import ROOT, execute, load_profile, sha
from run_sdk_smoke import module_at
from run_soc_dma import run_rtl, verify_output


def make_application(path, sample, expected, capacity):
    inputs = [value if value < 128 else value - 256 for value in sample]
    rows = ",\n    ".join(", ".join(map(str, inputs[i:i + 24])) for i in range(0, len(inputs), 24))
    classes = len(expected["logits"])
    logits = ", ".join(map(str, expected["logits"]))
    path.write_text(f"""#include "fault_nn.h"
#include "mmio.h"

fv_nn_status fv_native_run(const int8_t *, size_t, int8_t *, size_t, int32_t *, size_t, size_t *);
static const int8_t signal[] = {{
    {rows}
}};
static const int32_t expected[{classes}] = {{ {logits} }};
static int8_t scratch[{capacity}];

int main(void)
{{
    int32_t values[{classes}];
    size_t prediction;
    REG32(GPIO_OUT) = 1;
    fv_nn_status status = fv_native_run(signal, sizeof(signal), scratch, sizeof(scratch), values,
                                         {classes}, &prediction);
    REG32(GPIO_OUT) = 2;
    if (status != FV_NN_OK || prediction != {expected["class"]})
        return 2;
    for (size_t i = 0; i < {classes}; ++i)
        if (values[i] != expected[i])
            return 3;
    REG32(GPIO_OUT) = 7;
    REG32(UART_DATA) = 'N';
    return 1;
}}
""", encoding="ascii", newline="\n")


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("receipt", type=Path)
    cli.add_argument("model")
    cli.add_argument("--hardware", type=Path, required=True)
    cli.add_argument("--vivado", type=Path, required=True)
    cli.add_argument("--gcc-prefix", default="riscv64-unknown-elf")
    cli.add_argument("--replay-rtl", type=Path, help="Verify a completed raw RTL log against a rebuilt matching image")
    args = cli.parse_args()
    run_id = datetime.now(timezone.utc).strftime("k3-cc-native-v1-%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    evidence = ROOT / "evidence" / run_id
    evidence.mkdir()
    local = ROOT / ".tooling" / run_id
    local.mkdir()
    profile, lock = load_profile("fv1-asic-core")
    result = {"run_id": run_id, "exit": 1, "model": args.model,
              "hardware_commit": profile["hardware_commit"], "contract_sha256": lock["contract_sha256"]}
    try:
        raw_receipt = args.receipt.read_bytes()
        receipt = json.loads(raw_receipt)
        model = receipt["models"][args.model]
        expected = model["cases"][0]
        sample = (ROOT / ".tooling" / receipt["run_id"] / f"{args.model}.int8").read_bytes()
        code = args.receipt.parent / args.model / "model.c"
        if (receipt["exit"] != 0 or sha(code.read_bytes()) != model["source_sha256"]
                or sha(sample) != expected["input_sha256"] or len(sample) != expected["samples"]):
            raise ValueError("prepared inputs or generated C do not match the independent host evidence")
        result.update(host_receipt_sha256=sha(raw_receipt), model_sha256=model["model_sha256"],
                      input_sha256=sha(sample), expected_logits=expected["logits"], expected_class=expected["class"])
        main_src = local / "input.c"
        make_application(main_src, sample, expected, model["lowering"]["workspace_bytes"])
        sdk = module_at("native_sdk", ROOT / "packages/fault-sdk/build_soc.py")
        uart = module_at("native_uart", ROOT / "packages/fault-sdk/uart_boot.py")
        pack = module_at("native_pack", ROOT / "packages/fault-sdk/firmware.py")
        core = module_at("native_core", ROOT / "packages/fault-sim/core.py")
        soc = module_at("native_soc", ROOT / "packages/fault-sim/soc.py")
        nn, headers = ROOT / "packages/fault-nn", ROOT / "packages/fault-sdk"
        rom, symbols = sdk.build(ROOT, local, execute, args.gcc_prefix, profile, application=main_src,
                                 extra_sources=(code, nn / "fault_nn.c", nn / "fault_nn.h", headers / "fault_v_isa.h"),
                                 compiler_runtime=True, cflags=("-DFAULT_NN_V1_PACKED",))
        firmware = pack.pack((local / "firmware.elf").read_bytes(), profile, lock)
        (local / "firmware.fvp").write_bytes(firmware)
        manifest, package_rom = pack.inspect(firmware, profile, lock)
        if rom != package_rom:
            raise ValueError("packaged IMEM differs from linked IMEM")
        packet = uart.encode_packet(rom, profile)
        result.update(package_sha256=sha(firmware), firmware_sha256=sha(rom),
                      packet_sha256=sha(packet), elf_sections={item["name"]: item["size"] for item in manifest["segments"]})
        bus = soc.WordBus(profile)
        machine = core.Machine([int.from_bytes(rom[i:i + 4], "little") for i in range(0, len(rom), 4)], bus)
        retires = 0
        for _ in range(12_000_000):
            machine.step()
            if machine.halt is not None:
                break
            retires += 1
        output = {"gpio_out": 7, "uart_data": ord("N"), "program_status": 1}
        result["sim_retires"] = retires
        if machine.halt != (9, symbols["halt"], 0) or bus.output != output or bus.events or bus.accelerator_events:
            raise ValueError(f"compiled firmware failed FaultSim: {machine.halt} {bus.output}")
        result["stack_write_depth"] = symbols["__stack_top"] - min(address for address, _ in bus.stack_writes)
        # The RTL logs aligned write-data lanes. FaultSim stores effective byte addresses and unshifted values.
        stack = [(address & ~3, value << (8 * (address & 3))) for address, value in bus.stack_writes]
        modeled = {"halt": machine.halt, "output": output, "dma": [], "stack_writes": stack}
        if args.replay_rtl:
            original = args.replay_rtl.read_bytes()
            old = json.loads(original)
            raw = args.replay_rtl.with_name("rtl-xsim.stdout").read_bytes()
            keys = ("hardware_commit", "contract_sha256", "firmware_sha256", "input_sha256")
            if any(old[key] != result[key] for key in keys) or sha(raw) != old["files_sha256"]["rtl-xsim.stdout"]:
                raise ValueError("captured RTL run differs from the rebuilt firmware or trace hash")
            original_work = ROOT / ".tooling" / old["run_id"]
            original_packet = bytes.fromhex((original_work / "rtl/packet.hex").read_text(encoding="ascii"))
            if packet != original_packet:
                raise ValueError("rebuilt UART packet differs from the packet used in RTL")
            result.update(replayed_rtl_run=old["run_id"], original_receipt_sha256=sha(original),
                          original_rtl_stdout_sha256=sha(raw), original_package_sha256=old["package_sha256"],
                          rtl_sha256=old["rtl_sha256"])
            verify_output(raw.decode(errors="replace"), [modeled] * 2, result, timing_cases=1)
        else:
            run_rtl(args, local, profile, lock, packet, [modeled] * 2, result,
                    uart_clks=16, run_clks=20 * retires, timing_cases=1, sim_timeout=600)
        for boot in result["rtl_observations"]:
            writes = boot.pop("stack_writes")
            boot.update(stack_writes=len(writes), stack_writes_sha256=sha(json.dumps(writes).encode("ascii")))
            if boot["retirements"] != retires:
                raise ValueError("RTL retirement count differs from FaultSim")
        result["exit"] = 0
    except (OSError, RuntimeError, ValueError, KeyError) as error:
        result["error"] = str(error)
    # The local work folder contains the tune signal. Preserve log files and hashes in the repo.
    artifact_hashes = {}
    for folder in (local, local / "rtl"):
        for path in folder.iterdir() if folder.exists() else ():
            if path.suffix in (".json", ".stdout", ".stderr"):
                raw = path.read_bytes()
                name = f"{folder.name}-{path.name}" if folder != local else path.name
                (evidence / name).write_bytes(raw)
                artifact_hashes[name] = sha(raw)
    result["files_sha256"] = artifact_hashes
    (evidence / "receipt.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps({key: value for key, value in result.items()
                      if key not in ("files_sha256", "rtl_sha256", "rtl_observations")}))
    return result["exit"]


if __name__ == "__main__":
    raise SystemExit(main())
