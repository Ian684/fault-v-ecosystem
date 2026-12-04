"""Verify the PyVCD adapter on directed four-state, timing and malformed fixtures."""
import argparse
from datetime import datetime, timezone
import json
import subprocess
import sys
from pathlib import Path
from uuid import uuid4

from run_rtl import ROOT, execute, sha


def fixture(body, unit="1 ns", variables="$var wire 1 ! sig $end"):
    return f"$timescale {unit} $end\n$scope module top $end\n{variables}\n$upscope $end\n$enddefinitions $end\n{body}"


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--soc", type=Path, help="Also verify an SDK RTL run with a captured VCD")
    args = cli.parse_args()
    run_id = datetime.now(timezone.utc).strftime("k5-debug-vcd-%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    folder = ROOT / "evidence" / run_id
    folder.mkdir()
    good = [
        ("states", fixture("#0\n0!\n#2\nx!\n#3\nZ!\n"), "top.sig", [(0, "0"), (2_000_000, "x"), (3_000_000, "z")]),
        ("units_ns", fixture("#2\n1!\n"), "top.sig", [(2_000_000, "1")]),
        ("units_ps", fixture("#2000\n1!\n", "1 ps"), "top.sig", [(2_000_000, "1")]),
        ("vectors", fixture("#1\nb10 %\n#2\nbx %\n#3\nbz1 %\n", variables="$var reg 4 % value [3:0] $end"),
         "top.value", [(1_000_000, "0010"), (2_000_000, "xxxx"), (3_000_000, "zzz1")]),
        ("dumpvars", fixture("$dumpvars\n0!\n$end\n#4\n1!\n"), "top.sig", [(0, "0"), (4_000_000, "1")]),
        ("dump_gaps", fixture("#1\n$dumpoff\nx!\n$end\n#3\n$dumpon\n1!\n$end\n"),
         "top.sig", [(1_000_000, "x"), (3_000_000, "1")]),
        ("alias", fixture("#1\n1!\n", variables="$var wire 1 ! sig $end\n$var reg 1 ! alias $end"),
         "top.alias", [(1_000_000, "1")]),
    ]
    bad = [
        ("truncated_dump", fixture("$dumpvars\n0!\n"), "top.sig", "truncated VCD"),
        ("time_reversal", fixture("#2\n0!\n#1\n1!\n"), "top.sig", "timestamps moved backwards"),
        ("undeclared", fixture("1%\n"), "top.sig", "undeclared VCD identifier"),
        ("real", fixture("r1.0 !\n", variables="$var real 1 ! sig $end"), "top.sig", "unsupported or ambiguous"),
        ("missing_signal", fixture("0!\n"), "top.missing", "selected VCD signal is missing"),
        ("overflow_width", fixture("b11 !\n"), "top.sig", "exceeds its width"),
        ("bad_end", fixture("#2\n1!\n"), "top.sig", "unexpected final timestamp"),
        ("missing_scale", fixture("0!\n").split("\n", 1)[1], "top.sig", "incomplete VCD header"),
    ]
    report = {"run_id": run_id, "exit": 1, "positive": [], "rejected": []}
    try:
        for cases, section in ((good, "positive"), (bad, "rejected")):
            for name, content, signal, expected in cases:
                vcd = folder / f"{name}.vcd"
                vcd.write_text(content, encoding="ascii", newline="\n")
                call = [sys.executable, "-B", str(ROOT / "fv.py"), "debug", "waveform",
                        str(vcd), "--signal", signal]
                if name == "bad_end":
                    call += ["--end-fs", "4242"]
                proc = subprocess.run(call, capture_output=True, timeout=10, check=False)
                (folder / f"{name}.stdout").write_bytes(proc.stdout)
                (folder / f"{name}.stderr").write_bytes(proc.stderr)
                if section == "positive":
                    if proc.returncode:
                        raise ValueError(f"waveform fixture failed: {name}")
                    result = json.loads(proc.stdout)
                    if [(row["time_fs"], row["value"]) for row in result["changes"]] != expected:
                        raise ValueError(f"waveform values changed: {name}")
                    if name == "dump_gaps" and [event["enabled"] for event in result["dump_controls"]] != [False, True]:
                        raise ValueError("waveform lost dump transitions")
                elif not proc.returncode or expected.encode() not in proc.stderr:
                    raise ValueError(f"waveform input was not rejected as expected: {name}")
                report[section].append(name)
        if args.soc:
            path = args.soc.resolve()
            receipt = json.loads((path / "receipt.json").read_bytes())
            wave = path / "waveform.vcd"
            digest = sha(wave.read_bytes())
            if receipt["exit"] or digest != receipt["files_sha256"]["waveform.vcd"]:
                raise ValueError("VCD does not match the completed SDK RTL receipt")
            signals = ["boot_error", "running", "gpio_out", "debug_status"]
            command = [sys.executable, "-B", str(ROOT / "fv.py"), "debug", "waveform", str(wave)]
            for signal in signals:
                command.extend(("--signal", f"tb_soc_dma.{signal}"))
            actual = json.loads(execute(command, folder, "actual-rtl"))
            transitions = {signal: [row["value"] for row in actual["changes"]
                                    if row["signal"] == "tb_soc_dma." + signal] for signal in signals}
            boots = receipt["rtl_observations"]
            if (actual["omitted_changes"] or transitions["boot_error"] != ["x", "0", "1", "0"]
                    or transitions["running"].count("1") != len(boots)
                    or transitions["gpio_out"][0] != "xxxx"
                    or [int(value, 2) for value in transitions["gpio_out"] if value != "xxxx" and int(value, 2)]
                       != [boot["gpio"] for boot in boots]
                    or [int(value, 2) for value in transitions["debug_status"] if "x" not in value and int(value, 2) & 4]
                       != [boot["debug_status"] for boot in boots]):
                raise ValueError("captured waveform differs from CRC and boot observables")
            report["actual_rtl"] = {"run_id": receipt["run_id"], "waveform_sha256": digest, "boots": len(boots)}
        report["exit"] = 0
    except (OSError, ValueError, KeyError) as error:
        report["error"] = str(error)
    report["files_sha256"] = {path.name: sha(path.read_bytes()) for path in folder.iterdir() if path.is_file()}
    (folder / "receipt.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps({key: value for key, value in report.items() if key != "files_sha256"}))
    return report["exit"]


if __name__ == "__main__":
    raise SystemExit(main())
