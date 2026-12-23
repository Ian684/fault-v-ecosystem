"""Bitstreams of the four LAB04 shells for the PYNQ-Z2 (docs/adr/0057-lab04-own-cores-and-board.md).

  python -B tests/run_lab04_bitstreams.py --vivado D:/Xilinx/Vivado/2022.2/bin [--only soc10,cv32] [--mhz 50]
  python -B tests/run_lab04_bitstreams.py --verify evidence/<run id>

One bitstream per core: soc10 (the 1.0 chip, for B0, B1 and B2), zmmul (B3), pico (B4), cv32 (B5). The shell around the core
is the same source that the simulations run. The reports go into the evidence folder; the bitstreams themselves stay in the
build folder under .tooling, and the receipt holds their hashes.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import shutil
import sys
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))
import lab04_shell as shells  # noqa: E402
from run_lab04 import EXTERNAL, FREEZE, HW, blob, export, sha  # noqa: E402
from run_rtl import execute  # noqa: E402

GATE = ROOT / "tests/rtl/cv32e40p_fpga_clock_gate.sv"      # BUFGCE in place of the simulation clock gate
OWN = [GATE, *(shells.BOARD / name for name in ("shell.sv", "shell_top.v", "build.tcl"))]
MHZ = {"soc10": 50, "zmmul": 50, "pico": 50, "cv32": 40}
REPORTS = ("result.txt", "timing.rpt", "check_timing.rpt", "drc.rpt", "route.rpt", "util.rpt", "util_hier.rpt", "files.txt",
           "vivado.stdout")
HOOKS = {"compress.tcl": "set_property BITSTREAM.GENERAL.COMPRESS TRUE [current_design]\n",
         "one_process.tcl": "set_param general.maxThreads 1\n"}       # synthesis starts a process of 1.5 GB for every thread


def stage(work):
    """The pinned sources of the cores, as the simulations use them."""
    for name, pin in EXTERNAL.items():
        for path in ["picorv32.v"] if name == "picorv32" else ["rtl", "bhv", "cv32e40p_manifest.flist"]:
            export(HW.parent / "external" / name, pin, path, work)
    export(HW, FREEZE, "v2/rtl/v1_zmmul_p", work)
    export(HW, FREEZE, "final/design/rtl", work)
    (work / "sram.sv").write_bytes(blob("rtl/fpga/sky130_sram_fpga.sv"))
    (work / "ps_preset.tcl").write_bytes(blob("fpga/g8_board/ps_preset.tcl"))
    for path in OWN:                                       # a build does not see later edits
        (work / path.name).write_bytes(path.read_bytes())


def sources(work, shell):
    files = [p for p in shells.sources(work, shell) if p.name != "cv32e40p_sim_clock_gate.sv"]
    return [*files, *([work / GATE.name] if shell == "cv32" else []), work / "shell_top.v"]


def numbers(folder):
    """What the archived Vivado reports say."""
    result = dict(line.split(" ", 1) for line in (folder / "result.txt").read_text(encoding="utf-8").splitlines())
    area, timing = ((folder / name).read_text(encoding="utf-8") for name in ("util.rpt", "timing.rpt"))
    tree = (folder / "util_hier.rpt").read_text(encoding="utf-8")

    def cell(label):
        return float(re.search(rf"(?m)^\| {label}\s*\|\s*([\d.]+)\s*\|", area)[1])
    summary = re.search(r"\| Design Timing Summary\s*\n.*?WNS\(ns\)[^\n]*\n[^\n]*\n([^\n]+)", timing, re.S)[1].split()
    core = re.search(r"(?m)^\|\s+(?:u_core|u_soc)\s*\|\s*(\w+)\s*\|\s*(\d+)\s*\|\s*\d+\s*\|\s*\d+\s*\|\s*\d+\s*\|\s*(\d+)\s*\|\s*(\d+)\s*\|"
                     r"\s*(\d+)\s*\|\s*(\d+)\s*\|", tree)
    routed = re.search(r"# of nets with routing errors\.*\s*:\s*(\d+)", (folder / "route.rpt").read_text(encoding="utf-8"))
    return dict(mhz=float(result["actual_mhz"]), setup_slack_ns=float(summary[0]), setup_failing=int(summary[2]),
                hold_slack_ns=float(summary[4]), hold_failing=int(summary[6]), drc_errors=int(result["drc_errors"]),
                routing_errors=int(routed[1]), lut=int(cell("Slice LUTs")), ff=int(cell("Slice Registers")),
                bram=cell("Block RAM Tile"), dsp=int(cell("DSPs")),
                core=dict(zip(("module", "lut", "ff", "bram36", "bram18", "dsp"), [core[1], *map(int, core.groups()[1:])])),
                vivado=result["vivado"])


def usable(row):
    return row["setup_slack_ns"] >= 0 and row["hold_slack_ns"] >= 0 and not (
        row["setup_failing"] or row["hold_failing"] or row["drc_errors"] or row["routing_errors"])


def build(work, folder, shell, mhz, vivado):
    here = work / shell
    here.mkdir()
    files = sources(work, shell)
    if shell == "cv32":
        shutil.copytree(work / "rtl/include", here / "include")
    (here / "files.txt").write_text("\n".join(p.resolve().as_posix() for p in files) + "\n", encoding="utf-8", newline="\n")
    (here / "ps_preset.tcl").write_bytes((work / "ps_preset.tcl").read_bytes())
    for name, text in HOOKS.items():
        (here / name).write_text(text, newline="\n")
    (here / "build.tcl").write_bytes((work / "build.tcl").read_bytes())
    define, tag, _, _ = shells.SHELLS[shell]
    tool = vivado.resolve() / ("vivado.bat" if sys.platform == "win32" else "vivado")
    try:
        execute([str(tool), "-mode", "batch", "-source", "build.tcl", "-nojournal", "-nolog", "-tclargs", shell, str(mhz), define,
                 f"0x{tag:08x}"], here, "vivado", timeout=3000, process_tree=True)
    finally:
        (folder / shell).mkdir()
        for name in REPORTS:
            if (here / name).is_file():
                (folder / shell / name).write_bytes((here / name).read_bytes())
    row = numbers(folder / shell)
    print(shell, row, "usable" if usable(row) else "NOT USABLE", flush=True)
    return dict(requested_mhz=mhz, tag=tag, define=define, result=row, usable=usable(row),
                bitstream_sha256=sha((here / f"{shell}.bit").read_bytes()), hwh_sha256=sha((here / f"{shell}.hwh").read_bytes()),
                sources_sha256={p.relative_to(work).as_posix(): sha(p.read_bytes()) for p in files})


def verify(folder):
    receipt = json.loads((folder / "receipt.json").read_bytes())
    found = {p.relative_to(folder).as_posix(): sha(p.read_bytes()) for p in folder.rglob("*") if p.is_file() and p.name != "receipt.json"}
    if receipt["exit"] != 0 or receipt["files_sha256"] != found:
        raise ValueError("receipt or file hashes")
    for shell, row in receipt["shells"].items():
        if numbers(folder / shell) != row["result"] or usable(row["result"]) != row["usable"]:
            raise ValueError(f"{shell}: the reports say something else than the receipt")
    print(json.dumps({s: dict(usable=r["usable"], **r["result"]) for s, r in receipt["shells"].items()}, indent=1))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--vivado", type=Path)
    parser.add_argument("--only")
    parser.add_argument("--mhz", type=int)
    parser.add_argument("--jobs", type=int, default=1, help="builds at the same time; one needs about 3 GB of memory")
    parser.add_argument("--verify", type=Path)
    args = parser.parse_args()
    if args.verify:
        return verify(args.verify)
    if not args.vivado:
        parser.error("--vivado is needed for a new run")
    run = datetime.now(timezone.utc).strftime("lab04-bitstreams-%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    folder, work = ROOT / "evidence" / run, ROOT / ".tooling" / f"l4-{run[-8:]}"      # Vivado needs a short path
    folder.mkdir()
    work.mkdir()
    receipt = dict(run_id=run, exit=1, evidence_level="FPGA_BUILD", scope="placed, routed and timed for the PYNQ-Z2; not loaded",
                   hardware=FREEZE, external=EXTERNAL, build_folder=work.relative_to(ROOT).as_posix(), shells={},
                   software_sha256={p.relative_to(ROOT).as_posix(): sha(p.read_bytes()) for p in
                                    (Path(__file__).resolve(), ROOT / "tests/lab04_shell.py", *OWN)})
    print(folder, work, flush=True)
    try:
        stage(work)
        with ThreadPoolExecutor(args.jobs) as pool:
            wanted = args.only.split(",") if args.only else list(shells.SHELLS)
            rows = [(s, pool.submit(build, work, folder, s, args.mhz or MHZ[s], args.vivado)) for s in wanted]
            for shell, row in rows:
                receipt["shells"][shell] = row.result()
        receipt["exit"] = 0
    except Exception as error:
        receipt["error"] = f"{type(error).__name__}: {error}"
        raise
    finally:
        receipt["files_sha256"] = {p.relative_to(folder).as_posix(): sha(p.read_bytes()) for p in folder.rglob("*") if p.is_file()}
        (folder / "receipt.json").write_text(json.dumps(receipt, indent=1), encoding="utf-8", newline="\n")
    verify(folder)
    return 0 if all(row["usable"] for row in receipt["shells"].values()) else 1


if __name__ == "__main__":
    sys.exit(main())
