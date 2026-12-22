"""Exercise the public v1 job HAL on FaultSim and UART-loaded ASIC RTL."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
from uuid import uuid4

from run_rtl import ROOT, execute, load_profile, sha
from run_sdk_smoke import module_at
from run_soc_dma import run_rtl


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--hardware", type=Path, required=True)
    parser.add_argument("--vivado", type=Path, required=True)
    parser.add_argument("--gcc-prefix", default="riscv64-unknown-elf")
    parser.add_argument("--busy", action="store_true", help="measure live timeout and busy responses in RTL")
    args = parser.parse_args()
    profile, lock = load_profile("fv1-asic-core")
    folder = ROOT / "evidence" / (datetime.now(timezone.utc).strftime("k2-job-hal-%Y%m%dT%H%M%SZ-") + uuid4().hex[:8])
    folder.mkdir()
    result = {"run_id": folder.name, "exit": 1, "hardware_commit": profile["hardware_commit"],
              "contract_sha256": lock["contract_sha256"], "uart_clks_per_bit": 16,
              "live_rtl_only": args.busy}
    try:
        sdk = module_at("job_sdk", ROOT / "packages/fault-sdk/build_soc.py")
        core = module_at("job_core", ROOT / "packages/fault-sim/core.py")
        soc = module_at("job_soc", ROOT / "packages/fault-sim/soc.py")
        uart = module_at("job_uart", ROOT / "packages/fault-sdk/uart_boot.py")
        payload, symbols = sdk.build(
            ROOT, folder, execute, args.gcc_prefix, profile,
            application=ROOT / "examples/job-hal/main.c",
            extra_sources=(ROOT / "packages/fault-sdk/fault_v_job.h",),
            cflags=("-DFV_TEST_LIVE_JOB",) if args.busy else (),
        )
        halt = (9, symbols["halt"], 0)
        output = {"gpio_out": 9, "uart_data": ord("J"), "program_status": 1}
        left, right = symbols["left"], symbols["right"]
        scratch = next(region["base"] for region in profile["memory_map"] if region["name"] == "scratch")
        dma = [["read", left], ["write", scratch, 0x01020304],
               ["read", left + 4], ["write", scratch + 4, 0xff01fe02],
               ["read", symbols["samples"]], ["write", symbols["copied"], 1 << 16],
               ["read", symbols["samples"]], ["write", symbols["copied"], 2 << 16]]
        accelerator = [["read", left], ["read", right], ["read", left + 4], ["read", right + 4],
                       ["write", scratch + 16, 6]]
        stack_writes = None
        if args.busy:
            dmem = next(region["base"] for region in profile["memory_map"] if region["name"] == "DMEM")
            for i in range(64):
                dma.extend([["read", dmem + 0x400 + i * 4],
                            ["write", scratch + 0x100 + i * 4, 0x01020304]])
                accelerator.extend([["read", dmem + 0x400 + i * 4],
                                    ["read", dmem + 0x800 + i * 4]])
            accelerator.append(["write", scratch + 0x100, 192])
        else:
            bus = soc.WordBus(profile)
            words = [int.from_bytes(payload[i:i + 4], "little") for i in range(0, len(payload), 4)]
            trace, stop = core.run(words, bus=bus, max_steps=10000)
            if stop != halt or bus.output != output:
                raise ValueError(f"job HAL did not pass FaultSim: {stop} {bus.output}")
            for events, expected in ((bus.events, dma), (bus.accelerator_events, accelerator)):
                actual = [[kind, address, value] if kind == "write" else [kind, address]
                          for kind, address, value in events]
                if actual != expected:
                    raise ValueError(f"FaultSim job transactions differ from explicit expectations: {actual}")
            stack_writes = bus.stack_writes
            result["sim_retires"] = len(trace)
        result["firmware_sha256"] = sha(payload)
        run_rtl(args, folder, profile, lock, uart.encode_packet(payload, profile),
                [{"halt": halt, "output": output, "dma": dma, "accelerator": accelerator,
                  "stack_writes": stack_writes}] * 2, result, uart_clks=16)
        result["exit"] = 0
    except (ImportError, OSError, RuntimeError, ValueError, KeyError) as error:
        result["error"] = str(error)
    paths = [*folder.glob("*"), *(folder / "rtl").glob("*")]
    result["files_sha256"] = {p.relative_to(folder).as_posix(): sha(p.read_bytes())
                              for p in paths if p.is_file() and p.suffix in
                              {".stdout", ".stderr", ".json", ".elf", ".bin", ".c", ".h", ".S", ".ld", ".hex", ".txt"}}
    (folder / "receipt.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps({key: value for key, value in result.items() if key not in
                      {"files_sha256", "rtl_sha256", "rtl_observations"}}, indent=2))
    return result["exit"]


if __name__ == "__main__":
    raise SystemExit(main())
