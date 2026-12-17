"""Run native frozen models via the v1 ASIC's existing GPIO input pins."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import re
from struct import pack
import subprocess
import sys
from uuid import uuid4
from zlib import crc32

from run_rtl import ROOT, execute, hardware_blob, load_profile, sha
from run_sdk_smoke import module_at
from run_soc_dma import run_rtl

HOST = "k3-cc-native-20261204T094530Z-81baa670"
HOST_HASH = "02f7e9b61afc0392d8c6806a430dcf50595169bb43630db7e7a579037071830b"
FREEZES = {"kws10_primary_flat": "freeze_g1.json", "kws10_gap": "freeze_g1.json",
           "pu3_flat": "freeze_g1_pu.json", "pu3_gap": "freeze_g1_pu.json"}


def embedded_parameters(code):
    arrays = re.findall(r"static const (int8_t|int32_t) (\w+_(?:weight|bias))\[\d+\] = \{(.*?)\};",
                        code, re.S)
    if len(arrays) != 10:
        raise ValueError("independently tested model must have ten parameter arrays")
    return b"".join(pack(f"<{len(values)}{'b' if ctype == 'int8_t' else 'i'}", *values)
                    for ctype, _, raw in arrays for values in [[int(word) for word in re.findall(r"-?\d+", raw)]])


def verify_stack(profile, manifest, ranges):
    dmem = next(region for region in profile["memory_map"] if region["name"] == "DMEM")
    stack_top = dmem["base"] + dmem["size"]
    reserve = module_at("stack_sdk_firmware", ROOT / "packages/fault-sdk/firmware.py").STACK_RESERVE
    bss = next(item for item in manifest["segments"] if item["name"] == ".bss")
    first, second = ranges
    low, high = first
    if (first != second or high != stack_top or not high - reserve <= low < high or low % 16
            or bss["address"] + bss["size"] > high - reserve):
        raise ValueError("stack pointer differs across boots or exceeds the aligned stack partition")
    return {"stack_reserved_bytes": reserve, "observed_stack_peak": high - low}


def prepare(repo, name, work, profile):
    base = ROOT / "evidence" / HOST
    raw_index = (base / "receipt.json").read_bytes()
    if sha(raw_index) != HOST_HASH:
        raise ValueError("independent host verification receipt identity mismatch")
    original = json.loads(raw_index)["models"][name]
    expected = original["cases"][0]
    frozen = json.loads(hardware_blob(repo, original["commit"], f"v2/models/manifests/{FREEZES[name]}"))
    item = frozen["models"][name]
    raw_model = hardware_blob(repo, original["commit"], f"v2/{item['model']}")
    sample = (ROOT / ".tooling" / HOST / f"{name}.int8").read_bytes()
    known_code = (base / name / "model.c").read_bytes()
    if (sha(raw_model) != original["model_sha256"] or sha(known_code) != original["source_sha256"]
            or sha(sample) != expected["input_sha256"] or len(sample) != expected["samples"]):
        raise ValueError("input, model, or previous compiler output changed")
    compiler = module_at("stream_native", ROOT / "packages/fault-cc/native.py")
    ir = compiler.parse(json.loads(raw_model), sha(raw_model))
    scratch = next(region for region in profile["memory_map"] if region["name"] == "scratch")
    code, plan, parameters = compiler.lower_external(ir, scratch["size"])
    if parameters != embedded_parameters(known_code.decode("ascii")):
        raise ValueError("streamed parameters differ from the independent host C model")
    (work / "model.c").write_text(code, encoding="ascii", newline="\n")
    write_input_header(work, plan, parameters, sample, expected)
    return original, expected, plan, parameters, sample


def write_input_header(work, plan, parameters, sample, expected):
    logits = ", ".join(map(str, expected["logits"]))
    (work / "scenario_input.h").write_text(f"""#include <stdint.h>
#define PARAMETER_CRC 0x{crc32(parameters):08x}u
#define INPUT_CRC 0x{crc32(sample):08x}u
#define INPUT_COUNT {len(sample)}u
#define CLASS_COUNT {len(expected['logits'])}u
#define EXPECTED_CLASS {expected['class']}u
#define PARAMETER_SCRATCH {plan['scratch_weight_bytes']}u
#define WORKSPACE_BYTES {plan['workspace_bytes']}u
static const int32_t expected_logits[CLASS_COUNT] = {{ {logits} }};
""", encoding="ascii", newline="\n")


def simulate(payload, rom, profile, corrupted=False):
    core = module_at("stream_core", ROOT / "packages/fault-sim/core.py")
    soc = module_at("stream_soc", ROOT / "packages/fault-sim/soc.py")

    class Pins(soc.WordBus):
        position = 0
        input_value = 0

        def __init__(self, profile):
            super().__init__(profile)
            self.uart = []

        def read(self, address, size=4):
            if address != self.mmio["gpio_in"] or size != 4:
                return super().read(address, size)
            requested = self.output.get("gpio_out", 0)
            if requested in (8, 9) and (requested & 1) != (self.input_value >> 1) and self.position < len(payload) * 8:
                byte, bit = divmod(self.position, 8)
                self.input_value = (requested & 1) * 2 + (payload[byte] >> bit & 1)
                self.position += 1
            return self.input_value

        def write(self, address, value, size=4):
            super().write(address, value, size)
            if address == self.mmio["uart_data"]:
                self.uart.append(value & 255)

    bus = Pins(profile)
    machine = core.Machine([int.from_bytes(rom[i:i+4], "little") for i in range(0, len(rom), 4)], bus)
    for retired in range(30_000_000):
        machine.step()
        if machine.halt is not None:
            break
    else:
        raise ValueError("streamed firmware exceeded simulator retirement budget")
    if machine.halt[0] != 9 or bus.output.get("program_status") != (2 if corrupted else 1):
        raise ValueError(f"unexpected FaultSim result: {machine.halt} {bus.output}")
    return {"halt": machine.halt, "output": bus.output, "retired": retired, "gpio_bits": bus.position, "uart": bus.uart}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--model", choices=FREEZES, required=True)
    cli.add_argument("--hardware", type=Path, required=True)
    cli.add_argument("--vivado", type=Path)
    cli.add_argument("--verilator-wsl")
    cli.add_argument("--sim-only", action="store_true")
    cli.add_argument("--onnx", type=Path, help="build through the public FaultCC compile command")
    cli.add_argument("--packed", action="store_true", help="request the packed backend in the public compiler")
    args = cli.parse_args()
    if not args.sim_only and args.vivado is None and args.verilator_wsl is None:
        cli.error("--vivado or --verilator-wsl is required when running RTL")
    run_id = datetime.now(timezone.utc).strftime("k8-scenario-b-gpio-%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    evidence = ROOT / "evidence" / run_id
    local = ROOT / ".tooling" / run_id
    evidence.mkdir()
    local.mkdir()
    profile, lock = load_profile("fv1-asic-core")
    receipt = {"run_id": run_id, "exit": 1, "model": args.model, "evidence_level": "SIM",
               "scope": "Frozen native INT8 model, tune input, UART boot and GPIO streaming lab harness",
               "hardware_commit": profile["hardware_commit"], "contract_sha256": lock["contract_sha256"]}
    try:
        original, expected, plan, params, sample = prepare(args.hardware, args.model, local, profile)
        receipt.update(model_sha256=original["model_sha256"], frozen_commit=original["commit"], lowering=plan,
                       parameter_sha256=sha(params), input_sha256=sha(sample), expected_logits=expected["logits"],
                       expected_class=expected["class"], independent_host_receipt=HOST)
        sdk = module_at("stream_sdk", ROOT / "packages/fault-sdk/build_soc.py")
        packager = module_at("stream_pack", ROOT / "packages/fault-sdk/firmware.py")
        uart = module_at("stream_uart", ROOT / "packages/fault-sdk/uart_boot.py")
        work = local / "app"
        stream = params + sample
        if args.onnx:
            command = [sys.executable, "-B", str(ROOT / "fv.py"), "cc", "compile", str(args.onnx.resolve()),
                       "--target", profile["id"], "--mode", "full", "--out", str(work), "--input",
                       str(ROOT / ".tooling" / HOST / f"{args.model}.int8")]
            if args.packed:
                command.extend(("--backend", "packed"))
            deployment = json.loads(execute(command, local, "cc-deploy"))
            symbols = deployment["symbols"]
            if ((work / "gpio-input.bin").read_bytes() != stream
                    or (work / "model.c").read_bytes() != (local / "model.c").read_bytes()):
                raise ValueError("public compiler output differs from independent native parameter and source checks")
            rom = (work / "firmware.bin").read_bytes()
            package = (work / "firmware.fvp").read_bytes()
            receipt.update(deployment_command=command, onnx_sha256=deployment["ir"]["source_sha256"],
                           kernel_decision=deployment["kernel"])
        else:
            work.mkdir()
            nn = ROOT / "packages/fault-nn"
            rom, symbols = sdk.build(ROOT, work, execute, "riscv64-unknown-elf", profile,
                                     application=ROOT / "examples/scenario-b/gpio_model.c",
                                     extra_sources=(local / "model.c", local / "scenario_input.h", nn / "fault_nn.c",
                                                    nn / "fault_nn.h", ROOT / "packages/fault-sdk/fault_v_isa.h"),
                                     compiler_runtime=True, cflags=("-DFAULT_NN_V1_PACKED", "-save-temps=obj"))
            package = packager.pack((work / "firmware.elf").read_bytes(), profile, lock)
            (work / "firmware.fvp").write_bytes(package)
        compiled, image = packager.inspect(package, profile, lock)
        if rom != image:
            raise ValueError("GPIO firmware package changed the ROM")
        packet = uart.encode_packet(rom, profile)
        receipt.update(package_sha256=sha(package), firmware_sha256=sha(rom), uart_sha256=sha(packet),
                       elf_sections={item["name"]: item["size"] for item in compiled["segments"]})
        if args.onnx and (work / "uart.bin").read_bytes() != packet:
            raise ValueError("public compiler emitted a different UART frame")
        golden = {"gpio_out": 7, "uart_data": ord("N"), "program_status": 1}
        expected_uart = list(pack(f"<{len(expected['logits'])}iBB", *expected["logits"], expected["class"], ord("N")))
        sim = simulate(stream, rom, profile)
        if (sim["output"] != golden or sim["gpio_bits"] != 8 * len(stream) or sim["halt"][1] != symbols["halt"]
                or sim["uart"] != expected_uart):
            raise ValueError("streamed model did not consume the pinned sample or complete as expected")
        bad = simulate(bytes([stream[0] ^ 1]) + stream[1:], rom, profile, corrupted=True)
        if bad["gpio_bits"] != 8 * len(params) or "uart_data" in bad["output"]:
            raise ValueError("a corrupted parameter reached inference")
        receipt.update(faultsim=sim, corrupted_parameter_control=bad)
        if not args.sim_only:
            expected_boot = {"halt": sim["halt"], "output": golden, "uart": expected_uart, "dma": [], "stack_writes": None}
            run_rtl(args, local, profile, lock, packet, [expected_boot] * 2, receipt, uart_clks=16,
                    run_clks=20 * sim["retired"], timing_cases=1, sim_timeout=1800, gpio_payload=stream,
                    verilator_wsl=args.verilator_wsl, uart_bytes=len(expected_uart))
            receipt["compared_rtl_boots"] = 2
            receipt.update(verify_stack(profile, compiled, receipt["rtl_stack_ranges"]))
        (evidence / "firmware.fvp").write_bytes(package)
        receipt["exit"] = 0
    except (ImportError, KeyError, OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
        receipt["error"] = str(exc)
    # The input files remain in the local tooling directory. Track every tool observation's exact bytes.
    for dirname in ("", "app", "rtl"):
        src = local / dirname
        if src.exists():
            for path in src.iterdir():
                if path.is_file() and path.suffix in (".json", ".stdout", ".stderr"):
                    (evidence / (f"{dirname}-{path.name}" if dirname else path.name)).write_bytes(path.read_bytes())
    receipt["files_sha256"] = {path.name: sha(path.read_bytes()) for path in evidence.iterdir()}
    (evidence / "receipt.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps({key: value for key, value in receipt.items() if key not in ("files_sha256", "rtl_sha256")}))
    return receipt["exit"]


if __name__ == "__main__":
    raise SystemExit(main())
