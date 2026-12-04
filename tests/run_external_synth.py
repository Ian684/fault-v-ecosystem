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


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--vivado", type=Path, required=True)
    cli.add_argument("--cache", type=Path, default=ROOT / ".tooling/cores")
    cli.add_argument("--core", choices=("picorv32", "cv32e40p"), required=True)
    args = cli.parse_args()
    run = datetime.now(timezone.utc).strftime("k5-external-synth-%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    archive = ROOT / "evidence" / run
    archive.mkdir()
    work = ROOT / ".tooling" / run
    name, baseline, commit, url = next(item for item in CORES if item[0] == args.core)
    part, period = "xc7z020clg400-1", 20
    result = {"run_id": run, "baseline": baseline, "commit": commit, "part": part, "period_ns": period,
              "scope": "Out-of-context core synthesis; host memory, placement, route and bitstream are excluded",
              "evidence_level": "SYNTH", "exit": 1}
    try:
        core, sources, _ = materialize(name, baseline, commit, url, work, args.cache)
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
                         work, "vivado", timeout=600)
        report = (work / "utilization.txt").read_text(encoding="utf-8")
        lut = re.search(r"(?m)^\| Slice LUTs\*?\s*\|\s*(\d+)\s*\|", report)
        if not lut or not int(lut[1]) or not re.search(r"(?m)^FV_SYNTH_COMPLETE\s*$", output):
            raise ValueError("missing synthesized LUT result")
        result.update(exit=0, lut_count=int(lut[1]))
    except (RuntimeError, ValueError, OSError, subprocess.SubprocessError) as exc:
        result["error"] = str(exc)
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
