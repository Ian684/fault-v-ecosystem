"""Run the scalar FaultNN RV32I example through FaultSim and pinned ASIC RTL."""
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
    parser.add_argument("--hardware", required=True, type=Path)
    parser.add_argument("--vivado", required=True, type=Path)
    parser.add_argument("--gcc-prefix", default="riscv64-unknown-elf")
    parser.add_argument("--dma", action="store_true")
    args = parser.parse_args()
    profile, lock = load_profile("fv1-asic-core")
    run_id = datetime.now(timezone.utc).strftime("k2-nn-v1-%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    folder = ROOT / "evidence" / run_id
    folder.mkdir()
    result = {"run_id": run_id, "exit": 1, "scope": "Functional simulator and ASIC RTL simulation.",
              "target": profile["id"], "hardware_commit": profile["hardware_commit"],
              "contract_sha256": lock["contract_sha256"], "rtl_uart_clks_per_bit": 16,
              "rtl_program_budget_clks": 180000}
    try:
        sdk = module_at("sdk_soc", ROOT / "packages/fault-sdk/build_soc.py")
        uart = module_at("sdk_uart", ROOT / "packages/fault-sdk/uart_boot.py")
        packager = module_at("sdk_package", ROOT / "packages/fault-sdk/firmware.py")
        sim = module_at("nn_sim_core", ROOT / "packages/fault-sim/core.py")
        soc = module_at("nn_sim_soc", ROOT / "packages/fault-sim/soc.py")
        sources = tuple(ROOT / "packages/fault-nn" / name for name in ("fault_nn.c", "fault_nn.h"))
        options = ()
        if args.dma:
            sources += (ROOT / "packages/fault-nn/fault_nn_dma.h", ROOT / "packages/fault-sdk/fault_v_job.h")
            options = ("-DFV_TEST_NN_DMA",)
        payload, symbols = sdk.build(
            ROOT, folder, execute, args.gcc_prefix, profile,
            application=ROOT / "examples/nn-scalar/main.c", extra_sources=sources,
            compiler_runtime=True, cflags=options,
        )
        firmware = packager.pack((folder / "firmware.elf").read_bytes(), profile, lock)
        (folder / "firmware.fvp").write_bytes(firmware)
        _, rom = packager.inspect(firmware, profile, lock)
        if payload != rom:
            raise ValueError("firmware package IMEM differs from the linked entry image")
        result.update(firmware_bytes=len(rom), firmware_sha256=sha(rom),
                      package_sha256=sha(firmware))
        words = [int.from_bytes(rom[i:i + 4], "little") for i in range(0, len(rom), 4)]
        bus = soc.WordBus(profile)
        commits, halt = sim.run(words, bus=bus, max_steps=20000)
        output = {"uart_data": ord("N"), "gpio_out": 6, "program_status": 1}
        dma = [list(item if item[0] == "write" else item[:2]) for item in bus.events]
        scratch = next(item["base"] for item in profile["memory_map"] if item["name"] == "scratch")
        if args.dma:
            if ([item[0] for item in dma] != ["read", "write", "read", "write"]
                    or dma[2][1] != dma[0][1] + 4
                    or dma[1] != ["write", scratch, 0x04030201]
                    or dma[3] != ["write", scratch + 4, 0x0403FEFF]):
                raise ValueError(f"unexpected FaultNN DMA transactions: {dma}")
        if halt != (9, symbols["halt"], 0) or bus.output != output or (dma and not args.dma):
            raise ValueError(f"unexpected FaultSim result {halt} {bus.output}")
        expectation = {"halt": halt, "output": output, "dma": dma, "stack_writes": bus.stack_writes}
        if args.dma:
            result["dma_transactions"] = dma
        result["model"] = {"retirements": len(commits), "stack_writes": len(bus.stack_writes),
                           "halt": halt, "output": output}
        run_rtl(args, folder, profile, lock, uart.encode_packet(rom, profile),
                [expectation, expectation], result, uart_clks=result["rtl_uart_clks_per_bit"],
                run_clks=result["rtl_program_budget_clks"], timing_cases=1 if args.dma else 0)
        result["exit"] = 0
    except (ValueError, OSError, RuntimeError, KeyError) as error:
        result["error"] = str(error)
    paths = [*folder.glob("*"), *(folder / "rtl").glob("*")]
    result["files_sha256"] = {
        p.relative_to(folder).as_posix(): sha(p.read_bytes()) for p in paths
        if p.is_file() and p.suffix in
        {".c", ".h", ".S", ".ld", ".map", ".bin", ".elf", ".fvp", ".stdout", ".stderr", ".hex", ".txt"}
    }
    (folder / "receipt.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps({key: value for key, value in result.items()
                      if key not in {"files_sha256", "rtl_sha256", "rtl_observations"}}, indent=2))
    return result["exit"]


if __name__ == "__main__":
    raise SystemExit(main())
