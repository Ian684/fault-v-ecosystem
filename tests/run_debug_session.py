"""Verify FaultDebug scripts against the independently checked v1 SDK firmware."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import sys
from uuid import uuid4

from run_rtl import ROOT, execute, sha


def cmd(operation, **fields):
    return {"op": operation, **fields}


def positive_cases():
    dmem, scratch = 0x10000000, 0x10010000
    return [
        ("initial_registers", [cmd("registers")], {"pc": 0, "registers": [0] * 32}),
        ("symbolic_entry", [cmd("break", address="_start"), cmd("run")], {"reason": "breakpoint", "pc": 0}),
        ("break_main", [cmd("break", address="main"), cmd("run")], {"reason": "breakpoint", "pc": 0x88}),
        ("clear_break", [cmd("break", address="main"), cmd("clear_break", address="main"), cmd("run")],
         {"reason": "halt", "halt": [9, 0x38, 0], "retirements": 133}),
        ("step_jump", [cmd("step", limit=3)], {"reason": "step", "pc": 0x3C, "retirements": 3}),
        ("watch_byte_lane", [cmd("watch", address=dmem + 1), cmd("run")],
         {"reason": "watchpoint", "access": {"kind": "write", "address": dmem, "size": 4, "value": 0x01020304}}),
        ("watch_read", [cmd("watch", kind="read", address=dmem + 16), cmd("run")],
         {"reason": "watchpoint", "access": {"kind": "read", "address": dmem + 16, "size": 4, "value": 0}}),
        ("watch_unreferenced", [cmd("watch", address=scratch + 512), cmd("run")], {"reason": "halt"}),
        ("uninitialized_sram", [cmd("memory", address=dmem, size=4)], {"bytes": [None] * 4}),
        ("initialized_words", [cmd("break", address="main"), cmd("run"), cmd("memory", address=dmem, size=8)],
         {"bytes": [4, 3, 2, 1, 2, 254, 1, 255]}),
        ("dma_sram", [cmd("run"), cmd("memory", address=scratch, size=4)], {"bytes": [4, 3, 2, 1]}),
        ("taken_branch", [cmd("break", address=0x94), cmd("run"), cmd("step")], {"pc": 0xA0}),
        ("untaken_branch", [cmd("break", address=0x1C), cmd("run"), cmd("step")], {"pc": 0x20}),
        ("clear_history", [cmd("step", limit=3), cmd("reset"), cmd("history")], {"commits": []}),
        ("reset_sram", [cmd("run"), cmd("reset"), cmd("memory", address=scratch, size=4)], {"bytes": [None] * 4}),
        ("preserve_breaks", [cmd("break", address="main"), cmd("run"), cmd("reset"), cmd("run")],
         {"reason": "breakpoint", "pc": 0x88}),
        ("step_halted", [cmd("run"), cmd("step")], {"reason": "halt", "retirements": 133}),
        ("budget", [cmd("run", limit=2)], {"reason": "budget", "pc": 8, "retirements": 2}),
        ("hex_pc", [cmd("break", address="0x3c"), cmd("run")], {"reason": "breakpoint", "pc": 0x3C}),
        ("clear_watch", [cmd("watch", address=dmem), cmd("clear_watch", address=dmem), cmd("run")],
         {"reason": "halt"}),
        ("disassembly", [cmd("disassemble", address="init_data")], {"word": 0x10000297}),
        ("regions", [cmd("regions")], {"region": ("DMEM", dmem, 16384)}),
        ("history", [cmd("step", limit=3), cmd("history")], {"pcs": [0, 4, 8]}),
    ]


def negative_cases():
    return [
        ("side_effect_read", [cmd("memory", address=0x20000000, size=4)], "limited to SRAM"),
        ("bad_symbol", [cmd("break", address="missing")], "expected integer"),
        ("unaligned_pc", [cmd("break", address=2)], "outside the firmware"),
        ("zero_steps", [cmd("step", limit=0)], "expected integer"),
        ("bad_watch_kind", [cmd("watch", address=0x10000000, kind="unknown")], "read or write"),
        ("past_image", [cmd("disassemble", address=0x1000)], "outside the firmware"),
        ("bad_operation", [cmd("write_mmio")], "unsupported debug operation"),
    ]


def assert_result(name, observed, expected):
    if name == "disassembly":
        first = observed["instructions"][0]
        if first["word"] != expected["word"] or not first["from_listing"].startswith("auipc"):
            raise ValueError("unexpected native disassembly")
    elif name == "regions":
        if expected["region"] not in [(row["name"], row["base"], row["size"]) for row in observed["regions"]]:
            raise ValueError("pinned DMEM region missing")
    elif name == "history":
        if [row["pc"] for row in observed["commits"]] != expected["pcs"]:
            raise ValueError("unexpected retired instruction history")
    elif any(observed.get(key) != value for key, value in expected.items()):
        raise ValueError(f"debug scenario {name} differs: {observed}")


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("soc_run", type=Path)
    args = cli.parse_args()
    soc = args.soc_run.resolve()
    raw_receipt = (soc / "receipt.json").read_bytes()
    receipt = json.loads(raw_receipt)
    target = receipt["target"]
    assets = ("firmware.elf", "firmware-symbols.stdout", "disassembly.stdout")
    if receipt["exit"] or any(sha((soc / name).read_bytes()) != receipt["files_sha256"][name] for name in assets):
        raise ValueError("SDK fixture differs from its verified RTL receipt")
    run_id = datetime.now(timezone.utc).strftime("k5-debug-%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    folder = ROOT / "evidence" / run_id
    folder.mkdir()
    package = folder / "firmware.fvp"
    base = [sys.executable, "-B", str(ROOT / "fv.py")]
    execute([*base, "firmware", "pack", "--target", target, "--elf", str(soc / assets[0]),
             "--output", str(package)], folder, "pack")
    report = {"run_id": run_id, "exit": 1, "fixture_sha256": sha(raw_receipt), "positive": [], "negative": []}
    try:
        for cases, section in ((positive_cases(), "positive"), (negative_cases(), "negative")):
            for name, commands, expected in cases:
                script = folder / f"{name}.json"
                script.write_text(json.dumps(commands, indent=2) + "\n", encoding="utf-8", newline="\n")
                proc = subprocess.run([*base, "debug", "script", str(package), str(script), "--target", target,
                                       "--symbols", str(soc / assets[1]), "--listing", str(soc / assets[2])],
                                      capture_output=True, timeout=10, check=False)
                (folder / f"{name}.stdout").write_bytes(proc.stdout)
                (folder / f"{name}.stderr").write_bytes(proc.stderr)
                if section == "positive":
                    if proc.returncode:
                        raise ValueError(f"debug script failed: {name}")
                    assert_result(name, json.loads(proc.stdout)["results"][-1], expected)
                elif not proc.returncode or expected.encode() not in proc.stderr:
                    raise ValueError(f"debug script did not reject {name}")
                report[section].append(name)
        report["exit"] = 0
    except (OSError, ValueError, KeyError) as error:
        report["error"] = str(error)
    report["files_sha256"] = {p.name: sha(p.read_bytes()) for p in folder.iterdir() if p.is_file()}
    (folder / "receipt.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps({"run_id": run_id, "exit": report["exit"], "error": report.get("error"),
                      "positive": len(report["positive"]), "negative": len(report["negative"])}))
    return report["exit"]


if __name__ == "__main__":
    raise SystemExit(main())
