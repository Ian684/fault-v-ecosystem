"""Run the cooperative scheduler and IPC verification on host C, FaultSim and v1 RTL."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
from uuid import uuid4

from run_rtl import ROOT, execute, load_profile, sha
from run_sdk_smoke import module_at
from run_soc_dma import run_rtl


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--hardware", type=Path, required=True)
    cli.add_argument("--vivado", type=Path, required=True)
    cli.add_argument("--gcc-prefix", default="riscv64-unknown-elf")
    cli.add_argument("--gcc", default="gcc")
    cli.add_argument("--policy", choices=("round_robin", "priority_aging"), default="round_robin")
    cli.add_argument("--jobs", action="store_true", help="Run the SDK DMA/DOT4 ownership and drain exercise")
    args = cli.parse_args()
    run_id = datetime.now(timezone.utc).strftime("k4-os-v1-%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    folder = ROOT / "evidence" / run_id
    folder.mkdir()
    profile, lock = load_profile("fv1-asic-core")
    source = ROOT / "examples/cooperative-runtime" / ("jobs.c" if args.jobs else "main.c")
    package = ROOT / "packages/fault-os"
    local = ROOT / ".tooling" / run_id
    local.mkdir()
    result = {"run_id": run_id, "exit": 1, "policy": args.policy, "hardware_commit": profile["hardware_commit"],
              "contract_sha256": lock["contract_sha256"], "scope": "Three bounded counter tasks and directed IPC checks."}
    try:
        policy = "-DFV_OS_TEST_POLICY=FV_OS_" + args.policy.upper()
        sources = (package / "fault_os.c", package / "fault_os.h")
        if args.jobs:
            result["scope"] = "SDK DMA/DOT4 ownership, completion, cancellation drain and stale tickets after reset."
            sources += (package / "fault_os_job.c", package / "fault_os_job.h",
                        ROOT / "packages/fault-sdk/fault_v_job.h")
        else:
            executable = local / "native-test.exe"
            execute([args.gcc, "-std=c11", "-O2", "-Wall", "-Wextra", "-Werror", policy, "-I", str(package),
                     str(source), str(package / "fault_os.c"), "-o", str(executable)], folder, "host-build")
            execute([str(executable)], folder, "host-run")
        sdk = module_at("os_sdk", ROOT / "packages/fault-sdk/build_soc.py")
        uart = module_at("os_uart", ROOT / "packages/fault-sdk/uart_boot.py")
        pack = module_at("os_pack", ROOT / "packages/fault-sdk/firmware.py")
        core = module_at("os_core", ROOT / "packages/fault-sim/core.py")
        soc = module_at("os_soc", ROOT / "packages/fault-sim/soc.py")
        rom, symbols = sdk.build(ROOT, folder, execute, args.gcc_prefix, profile, application=source,
                                 extra_sources=sources,
                                 compiler_runtime=True, cflags=(policy,))
        firmware = pack.pack((folder / "firmware.elf").read_bytes(), profile, lock)
        (folder / "firmware.fvp").write_bytes(firmware)
        manifest, package_rom = pack.inspect(firmware, profile, lock)
        if rom != package_rom:
            raise ValueError("packed OS IMEM does not match the linked image")
        bus = soc.WordBus(profile)
        trace, halt = core.run([int.from_bytes(rom[i:i + 4], "little") for i in range(0, len(rom), 4)],
                               bus=bus, max_steps=500000)
        output = {"gpio_out": 7, "uart_data": ord("J" if args.jobs else "O"), "program_status": 1}
        dma, accelerator = [], []
        if args.jobs:
            a, b = symbols["left"], symbols["right"]
            scratch = next(row["base"] for row in profile["memory_map"] if row["name"] == "scratch")
            for base in (scratch, scratch + 16):
                dma.extend([["read", a], ["write", base, 0x01020304],
                            ["read", a + 4], ["write", base + 4, 0xFF01FE02]])
            for destination in (scratch + 32, scratch + 36):
                accelerator.extend([["read", a], ["read", b], ["read", a + 4], ["read", b + 4],
                                    ["write", destination, 10]])
        else:
            result["checked_dispatches_per_boot"] = 1152
        sim_dma = [list(item if item[0] == "write" else item[:2]) for item in bus.events]
        sim_accel = [list(item if item[0] == "write" else item[:2]) for item in bus.accelerator_events]
        if halt != (9, symbols["halt"], 0) or bus.output != output or sim_dma != dma or sim_accel != accelerator:
            raise ValueError(f"cooperative scheduler firmware failed FaultSim: {halt} {bus.output}")
        stack = [(address & ~3, value << (8 * (address & 3))) for address, value in bus.stack_writes]
        result.update(sim_retires=len(trace),
                      stack_write_depth=symbols["__stack_top"] - min(address for address, _ in stack),
                      firmware_sha256=sha(rom), package_sha256=sha(firmware),
                      elf_sections={item["name"]: item["size"] for item in manifest["segments"]})
        modeled = {"halt": halt, "output": output, "dma": dma, "accelerator": accelerator,
                   "stack_writes": None if args.jobs else stack}
        run_rtl(args, folder, profile, lock, uart.encode_packet(rom, profile), [modeled] * 2, result,
                uart_clks=16, run_clks=20 * len(trace), timing_cases=1, sim_timeout=240)
        for boot in result["rtl_observations"]:
            writes = boot.pop("stack_writes")
            boot.update(stack_writes=len(writes), stack_writes_sha256=sha(json.dumps(writes).encode("ascii")))
            if not args.jobs and boot["retirements"] != len(trace):
                raise ValueError("RTL retirement count differs from FaultSim")
        result["exit"] = 0
    except (OSError, RuntimeError, ValueError, KeyError) as error:
        result["error"] = str(error)
    suffixes = (".stdout", ".stderr", ".json", ".elf", ".map", ".bin", ".fvp", ".hex", ".c", ".h", ".S", ".ld", ".txt")
    result["files_sha256"] = {path.relative_to(folder).as_posix(): sha(path.read_bytes())
                              for path in [*folder.glob("*"), *(folder / "rtl").glob("*")]
                              if path.is_file() and path.suffix in suffixes}
    (folder / "receipt.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps({key: value for key, value in result.items() if key not in ("files_sha256", "rtl_sha256")}))
    return result["exit"]


if __name__ == "__main__":
    raise SystemExit(main())
