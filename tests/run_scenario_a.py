"""Run the software and v1 RTL part of the general developer scenario."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import sys
from uuid import uuid4

from run_rtl import ROOT, execute, load_profile, sha
from run_sdk_smoke import module_at
from run_soc_dma import run_rtl

TARGET = "fv1-asic-core"
SOURCE = ROOT / "examples/scenario-a/main.c"


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--hardware", type=Path, required=True)
    cli.add_argument("--vivado", type=Path, required=True)
    cli.add_argument("--runtime-probe", action="store_true")
    args = cli.parse_args()
    run_id = datetime.now(timezone.utc).strftime("k8-scenario-a-v1-%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    folder = ROOT / "evidence" / run_id
    folder.mkdir()
    app = folder / "app"
    package = app / "firmware.fvp"
    trace = folder / "scenario-a.jsonl"
    profile, lock = load_profile(TARGET)
    receipt = {"run_id": run_id, "exit": 1, "evidence_level": "SIM", "scope": "New C source through v1 ASIC RTL UART",
               "target": TARGET, "hardware_commit": profile["hardware_commit"], "contract_sha256": lock["contract_sha256"]}

    def fv(name, *parts):
        argv = [sys.executable, "-B", str(ROOT / "fv.py"), *map(str, parts)]
        return json.loads(execute(argv, folder, name))

    try:
        source = SOURCE
        if args.runtime_probe:
            source = folder / "runtime-probe.c"
            original = SOURCE.read_text(encoding="ascii")
            probe = """
    volatile int32_t dividend = -12345;
    volatile int32_t divisor = 37;
    volatile uint32_t unsigned_left = 12345, unsigned_right = 37;
    if (dividend / divisor != -333 || dividend % divisor != -24
        || unsigned_left / unsigned_right != 333u || unsigned_left % unsigned_right != 24u
        || unsigned_left * unsigned_right != 456765u)
        return 9;
"""
            source.write_text(original.replace("    completed = 1;", probe + "    completed = 1;"),
                              encoding="ascii", newline="\n")
        built = fv("build", "firmware", "build", "--target", TARGET, "--source", source, "--output-dir", app)
        if args.runtime_probe:
            helpers = ("__divsi3", "__modsi3", "__udivsi3", "__umodsi3", "__mulsi3")
            if any(helper not in built["symbols"] for helper in helpers):
                raise ValueError("runtime probe did not link the expected RV32I compiler helpers")
            receipt["rv32i_helpers"] = list(helpers)
        sim = fv("sim", "sim", "run", package, "--target", TARGET, "--trace", trace)
        replay = fv("replay", "sim", "replay", package, "--target", TARGET, "--trace", trace)
        words = (0x04030201, 0x0403feff)
        src = built["symbols"]["capture"]
        dst = 0x10010000
        expected = {"gpio_out": 14, "uart_data": ord("A"), "program_status": 1}
        reference = []
        for offset, word in enumerate(words):
            reference.extend([["read", src + 4 * offset, word], ["write", dst + 4 * offset, word]])
        dot4 = []
        for line in trace.read_bytes().splitlines():
            item = json.loads(line)
            if item["type"] == "commit" and item["insn"] & 0xfe00707f == 0x0b:
                dot4.append(item["value"])
        raw = (app / "firmware.bin").read_bytes()
        if (sim["dma_transactions"] != reference or sim["output"] != expected or sorted(dot4) != [4, 10]
                or sim["package_sha256"] != built["package_sha256"] or sha(raw) != built["rom_sha256"]
                or sim["halt"] != [9, built["symbols"]["halt"], 0] or replay["replay_verified"] is not True):
            raise ValueError("SDK package or directed simulator oracle disagrees")
        commands = folder / "debug-commands.json"
        commands.write_text(json.dumps([{"op": "break", "address": "main"}, {"op": "run", "limit": 1024},
                                        {"op": "memory", "address": hex(src), "size": 8}, {"op": "step"},
                                        {"op": "history"}]), encoding="utf-8")
        debug = fv("debug", "debug", "script", package, commands, "--target", TARGET,
                   "--symbols", app / "firmware-symbols.stdout", "--listing", app / "disassembly.stdout")
        _, stopped, memory, step, _ = debug["results"]
        if (debug["package_sha256"] != built["package_sha256"] or stopped["reason"] != "breakpoint"
                or bytes(memory["bytes"]) != b"\x01\x02\x03\x04\xff\xfe\x03\x04"
                or step["retirements"] != stopped["retirements"] + 1):
            raise ValueError("FaultDebug did not observe the expected initialized source")
        uart = module_at("scenario_uart", ROOT / "packages/fault-sdk/uart_boot.py")
        packet = uart.encode_packet(raw, profile)
        (folder / "uart.bin").write_bytes(packet)
        rtl_expected = {"halt": sim["halt"], "output": expected, "stack_writes": None,
                        "dma": [row[:2] if row[0] == "read" else row for row in reference]}
        run_rtl(args, folder, profile, lock, packet, [rtl_expected] * 2, receipt, uart_clks=16, waveform=True)
        wave = fv("wave", "debug", "waveform", folder / "waveform.vcd",
                  "--signal", "configured_soc_bench.test.running", "--signal", "configured_soc_bench.test.gpio_out")
        receipt.update(exit=0, source_sha256=built["source_sha256"], firmware_sha256=sha(raw),
                       package_sha256=built["package_sha256"], uart_sha256=sha(packet),
                       compared_boots=2, simulator_retirements=sim["retirements"], custom_dot4_results=dot4,
                       expected_io=expected, waveform_changes=len(wave["changes"]))
    except (OSError, ValueError, KeyError, RuntimeError, subprocess.SubprocessError) as exc:
        receipt["error"] = str(exc)
    paths = [*folder.glob("*"), *app.glob("*"), *(folder / "rtl").glob("*")]
    include = {".stdout", ".stderr", ".json", ".jsonl", ".elf", ".map", ".fvp", ".bin", ".hex", ".vcd",
               ".c", ".h", ".S", ".ld", ".tcl", ".txt"}
    receipt["files_sha256"] = {path.relative_to(folder).as_posix(): sha(path.read_bytes()) for path in paths
                               if path.is_file() and path.suffix in include and path.name != "model.v"}
    (folder / "receipt.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps({key: receipt[key] for key in ("run_id", "exit", "scope", "error") if key in receipt}))
    return receipt["exit"]


if __name__ == "__main__":
    raise SystemExit(main())
