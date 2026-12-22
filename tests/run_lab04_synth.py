"""FPGA synthesis of B3, B4 and B5 in the configuration that the LAB04 simulations run.

LAB04 asks for RTL simulation and FPGA synthesis of the same cores. The archived synthesis (k5-external-synth-*) used
other settings: PicoRV32 without the fast multiplier and the barrel shifter, CV32E40P without Xpulp, and there was no
synthesis of v1_zmmul_p, the B3 core. Here the sources are staged by run_lab04.py and the parameters are read from the
staged testbenches, so both sides cannot drift apart. Core only, out of context: memories, placement, routing and
bitstream are not included, so the timing is an estimate.

  python -B tests/run_lab04_synth.py --vivado D:/Xilinx/Vivado/2022.2/bin
  python -B tests/run_lab04_synth.py --verify evidence/<run id>
"""
import argparse
import contextlib
from datetime import datetime, timezone
import io
import json
from pathlib import Path
import re
import sys
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))
import run_lab04 as probe  # noqa: E402
from run_rtl import execute, sha  # noqa: E402

PART, PERIOD_NS = "xc7z020clg400-1", 20
GATE = ROOT / "tests/rtl/cv32e40p_fpga_clock_gate.sv"      # BUFGCE in place of the simulation clock gate
TOPS = {"B3": ("fault_v_cpu", "clk"), "B4": ("picorv32", "clk"), "B5": ("cv32e40p_top", "clk_i")}
REPORTS = ("core.xdc", "synth.tcl", "vivado.stdout", "vivado.stderr", "utilization.txt", "timing.txt")


def parameters(work):
    """Core parameters as the simulated testbenches set them; B5's Xpulp switch comes from the Verilator command."""
    build = (ROOT / "tests/lab04.sh").read_text(encoding="utf-8")
    pulp = re.search(r"-GCOREV_PULP=(\d)", build)[1]
    result = {"B3": {}}
    for core, name, bench in (("B4", "picorv32", "tb_picorv32.v"), ("B5", "cv32e40p_top", "tb_cv32e40p.sv")):
        text = re.search(name + r" #\((.*?)\)\s*cpu\s*\(", (work / bench).read_text(encoding="utf-8"), re.S)[1]
        result[core] = {k: v.replace("COREV_PULP", pulp) for k, v in re.findall(r"\.(\w+)\(([^()]*)\)", text)}
    if not re.search(r"\bfault_v_cpu\s+\w+\s*\(", (work / "v2/rtl/v1_zmmul_p/fault_v_soc.sv").read_text(encoding="utf-8")):
        raise ValueError("B3: the SoC sets CPU parameters that this script does not know")
    return result


def sources(work):
    folder = work / "v2/rtl/v1_zmmul_p"
    packages = [folder / "fault_v_pkg.sv", folder / "a_stream_pkg.sv"]
    b3 = packages + sorted(p for p in folder.glob("*.sv") if p not in packages)
    b5 = []
    for line in (work / "cv32e40p_manifest.flist").read_text(encoding="utf-8").splitlines():
        name = line.strip().removeprefix("${DESIGN_RTL_DIR}/")
        if name != line.strip() and not name.startswith("../"):              # "../" holds the simulation-only files
            b5.append(work / "rtl" / name)
    return {"B3": b3, "B4": [work / "picorv32.v"], "B5": [*b5, GATE]}


def script(core, files, generic):
    top, _ = TOPS[core]
    generics = f" -generic {{{' '.join(f'{k}={v}' for k, v in generic.items())}}}" if generic else ""
    listed = " ".join(f"{{{p.resolve().as_posix()}}}" for p in files)
    return (f"set_param general.maxThreads 2\nread_verilog -sv [list {listed}]\nread_xdc core.xdc\n"
            f"synth_design -top {top} -part {PART} -mode out_of_context{generics}\n"
            "report_utilization -file utilization.txt\nreport_timing_summary -file timing.txt\nputs FV_SYNTH_COMPLETE\n")


def numbers(folder):
    """Area and slack from the archived Vivado reports."""
    area = (folder / "utilization.txt").read_text(encoding="utf-8")
    timing = (folder / "timing.txt").read_text(encoding="utf-8")
    log = (folder / "vivado.stdout").read_text(encoding="utf-8", errors="replace")
    if not re.search(r"(?m)^FV_SYNTH_COMPLETE\s*$", log):
        raise ValueError(f"{folder.name}: synthesis did not finish")

    def cell(label):
        return float(re.search(rf"(?m)^\| {label}\*?\s*\|\s*([\d.]+)\s*\|", area)[1])
    slack = float(re.search(r"\| Design Timing Summary\s*\n.*?WNS\(ns\)[^\n]*\n[^\n]*\n\s*(-?\d+\.\d+)", timing, re.S)[1])
    result = dict(lut=int(cell("Slice LUTs")), ff=int(cell("Slice Registers")), dsp=int(cell("DSPs")), bram=cell("Block RAM Tile"),
                  setup_slack_ns=slack, estimated_period_ns=round(PERIOD_NS - slack, 3),
                  vivado=re.search(r"(?m)^\*{6} Vivado v([^\r\n]+)", log)[1].strip())
    if not result["lut"] or not result["ff"]:
        raise ValueError(f"{folder.name}: empty netlist")
    return result


def verify(folder):
    receipt = json.loads((folder / "receipt.json").read_bytes())
    found = {p.relative_to(folder).as_posix(): sha(p.read_bytes()) for p in folder.rglob("*") if p.is_file() and p.name != "receipt.json"}
    if receipt["exit"] != 0 or receipt["files_sha256"] != found:
        raise ValueError("receipt or file hashes")
    for core, row in receipt["cores"].items():
        text = (folder / core / "synth.tcl").read_text(encoding="utf-8")
        generic = dict(pair.split("=", 1) for pair in re.search(r"-generic \{(.*?)\}", text)[1].split()) if row["parameters"] else {}
        if generic != row["parameters"] or numbers(folder / core) != row["result"] or f"-top {TOPS[core][0]} -part {PART}" not in text:
            raise ValueError(f"{core}: reports or settings differ from the receipt")
    print(json.dumps({core: row["result"] for core, row in receipt["cores"].items()}, indent=1))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--vivado", type=Path)
    parser.add_argument("--verify", type=Path)
    args = parser.parse_args()
    if args.verify:
        return verify(args.verify)
    if not args.vivado:
        parser.error("--vivado is needed for a new run")
    run = datetime.now(timezone.utc).strftime("lab04-synth-%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    folder, work = ROOT / "evidence" / run, ROOT / ".tooling" / run
    folder.mkdir()
    work.mkdir()
    result = dict(run_id=run, exit=1, evidence_level="SYNTH", part=PART, period_ns=PERIOD_NS,
                  scope="core only, out of context; no memories, placement, routing or bitstream",
                  hardware=probe.FREEZE, external=probe.EXTERNAL, cores={})
    try:
        with contextlib.redirect_stdout(io.StringIO()):                     # the generator prints one line per cell
            probe.prepare(work)
        settings, files = parameters(work), sources(work)
        for core, (top, clock) in TOPS.items():
            here = work / core
            here.mkdir()
            (here / "core.xdc").write_text(f"create_clock -name core_clk -period {PERIOD_NS} [get_ports {clock}]\n", newline="\n")
            (here / "synth.tcl").write_text(script(core, files[core], settings[core]), encoding="utf-8", newline="\n")
            tool = args.vivado.resolve() / ("vivado.bat" if sys.platform == "win32" else "vivado")
            try:
                execute([str(tool), "-mode", "batch", "-source", "synth.tcl", "-nojournal", "-nolog"], here, "vivado",
                        timeout=1500, process_tree=True)
            finally:
                (folder / core).mkdir()
                for name in REPORTS:
                    if (here / name).is_file():
                        (folder / core / name).write_bytes((here / name).read_bytes())
            result["cores"][core] = dict(top=top, parameters=settings[core], result=numbers(folder / core),
                                         sources_sha256={(p.relative_to(work) if p != GATE else p.relative_to(ROOT)).as_posix():
                                                         sha(p.read_bytes()) for p in files[core]})
            print(core, result["cores"][core]["result"], flush=True)
        result["exit"] = 0
    except Exception as error:
        result["error"] = f"{type(error).__name__}: {error}"
        raise
    finally:
        result["software_sha256"] = {p: sha((ROOT / p).read_bytes()) for p in ("tests/run_lab04_synth.py", "tests/run_lab04.py", "tests/lab04.sh")}
        result["files_sha256"] = {p.relative_to(folder).as_posix(): sha(p.read_bytes()) for p in folder.rglob("*") if p.is_file()}
        (folder / "receipt.json").write_text(json.dumps(result, indent=1) + "\n", encoding="utf-8", newline="\n")
    verify(folder)
    print(folder)


if __name__ == "__main__":
    sys.exit(main())
