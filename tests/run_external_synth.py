"""Synthesize the pinned external FPGA cores under a common core-only constraint."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import subprocess
import sys
from uuid import uuid4

from run_external_cores import materialize
from run_external_heads import CORES
from run_rtl import ROOT, execute, sha

PICO_VARIANTS = {
    "balanced": {"TWO_STAGE_SHIFT": 1, "BARREL_SHIFTER": 0, "TWO_CYCLE_ALU": 0},
    "barrel": {"TWO_STAGE_SHIFT": 0, "BARREL_SHIFTER": 1, "TWO_CYCLE_ALU": 0},
    "two-cycle-alu": {"TWO_STAGE_SHIFT": 1, "BARREL_SHIFTER": 0, "TWO_CYCLE_ALU": 1},
}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--vivado", type=Path, required=True)
    cli.add_argument("--cache", type=Path, default=ROOT / ".tooling/cores")
    cli.add_argument("--core", choices=("picorv32", "cv32e40p"), required=True)
    cli.add_argument("--variant", choices=PICO_VARIANTS)
    cli.add_argument("--timeout", type=int, default=600)
    args = cli.parse_args()
    if args.variant and args.core != "picorv32":
        cli.error("--variant applies to picorv32 only")
    if not 1 <= args.timeout <= 1800:
        cli.error("--timeout must be 1–1800 seconds")
    run = datetime.now(timezone.utc).strftime("k5-external-synth-%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    archive = ROOT / "evidence" / run
    archive.mkdir()
    work = ROOT / ".tooling" / run
    name, baseline, commit, url = next(item for item in CORES if item[0] == args.core)
    part, period = "xc7z020clg400-1", 20
    result = {"run_id": run, "baseline": baseline, "commit": commit, "part": part, "period_ns": period,
              "variant": args.variant,
              "timeout_seconds": args.timeout, "runner_sha256": sha(Path(__file__).read_bytes()),
              "scope": "Out-of-context core synthesis; host memory, placement, route and bitstream are excluded",
              "evidence_level": "SYNTH", "exit": 1}
    try:
        core, sources, _ = materialize(name, baseline, commit, url, work, args.cache)
        if args.variant:
            core["config"].update(PICO_VARIANTS[args.variant])
        if baseline == "B5":
            core["config"]["COREV_PULP"] = 0
            sources.remove("bhv/cv32e40p_sim_clock_gate.sv")
            fpga = ROOT / "tests/rtl/cv32e40p_fpga_clock_gate.sv"
            (work / fpga.name).write_bytes(fpga.read_bytes())
            del core["rtl_sha256"]["bhv/cv32e40p_sim_clock_gate.sv"]
            core["rtl_sha256"][fpga.name] = sha(fpga.read_bytes())
            sources.append(fpga.name)
        result.update(core)
        top, clock = ("picorv32", "clk") if baseline == "B4" else ("cv32e40p_top", "clk_i")
        generic = " ".join(f"{key}={value}" for key, value in core["config"].items())
        script = f"""set_param general.maxThreads 2
read_verilog -sv {{{' '.join(sources)}}}
read_xdc core.xdc
synth_design -top {top} -part {part} -mode out_of_context -generic {{{generic}}}
report_utilization -file utilization.txt
report_timing_summary -file timing.txt
puts FV_SYNTH_COMPLETE
"""
        (work / "core.xdc").write_text(f"create_clock -name core_clk -period {period} [get_ports {clock}]\n",
                                       encoding="ascii", newline="\n")
        (work / "synth.tcl").write_text(script, encoding="ascii", newline="\n")
        tool = args.vivado.resolve() / ("vivado.bat" if sys.platform == "win32" else "vivado")
        output = execute([str(tool), "-mode", "batch", "-source", "synth.tcl", "-nojournal", "-nolog"],
                         work, "vivado", timeout=args.timeout, process_tree=True)
        report = (work / "utilization.txt").read_text(encoding="utf-8")
        timing = (work / "timing.txt").read_text(encoding="utf-8")
        lut = re.search(r"(?m)^\| Slice LUTs\*?\s*\|\s*(\d+)\s*\|", report)
        wns = re.search(r"\| Design Timing Summary\s*\n.*?WNS\(ns\)[^\n]*\n[^\n]*\n\s*(-?\d+\.\d+)", timing, re.S)
        version = re.search(r"(?m)^\*{6} Vivado v([^\r\n]+)", output)
        if not lut or not int(lut[1]) or not wns or not version or not re.search(r"(?m)^FV_SYNTH_COMPLETE\s*$", output):
            raise ValueError("missing synthesized LUT, timing or tool identity")
        result.update(exit=0, lut_count=int(lut[1]), setup_slack_ns=float(wns[1]), vivado_version=version[1])
    except (RuntimeError, ValueError, OSError, subprocess.SubprocessError) as exc:
        result["error"] = str(exc)
        stderr = work / "vivado.stderr"
        result["failure_status"] = ("TIMED_OUT" if stderr.is_file() and stderr.read_bytes().endswith(b"\nTIMEOUT\n")
                                    else "FAILED")
    for name in ("core.xdc", "synth.tcl", "vivado.stdout", "vivado.stderr", "vivado.json", "utilization.txt",
                 "timing.txt", "cv32e40p_fpga_clock_gate.sv", "LICENSE", "COPYING"):
        path = work / name
        if path.is_file():
            (archive / name).write_bytes(path.read_bytes())
    result["files_sha256"] = {p.name: sha(p.read_bytes()) for p in archive.iterdir()}
    (archive / "receipt.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps({key: value for key, value in result.items() if key not in ("files_sha256", "rtl_sha256")}))
    return result["exit"]


if __name__ == "__main__":
    raise SystemExit(main())
