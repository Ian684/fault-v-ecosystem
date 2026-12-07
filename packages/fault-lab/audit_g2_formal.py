"""Check the committed G2 bounded-formal records without rerunning Claude's tools."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import sys
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from fv import ROOT, hardware_blob, sha

COMMIT = "788d5617d3a6107545e23705ba46391ffbecb407"
PREFIX = "v2/verify/formal/"
MUTANTS = {"mut_f6_stale_done": ("P8a", 67), "mut_f7_err_issues": ("P6", 65),
           "mut_f8_abort_issues": ("P7", 66)}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--hardware", type=Path, required=True)
    args = cli.parse_args()
    run_id = datetime.now(timezone.utc).strftime("k5-g2-formal-audit-%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    output = ROOT / "evidence" / run_id
    output.mkdir()

    def read(name):
        raw = hardware_blob(args.hardware, COMMIT, PREFIX + name)
        (output / name).write_bytes(raw)
        return raw.decode("utf-8")

    harness = read("fv2_dot_engine_formal.sv")
    assumptions = re.findall(r"\bassume\s*\(([^;]+)\);", harness)
    if assumptions != ["groups <= 3", "outputs <= 3"] or re.search(r"\bcover\s*\(", harness):
        raise ValueError("formal scope differs from the committed G2 harness audit")
    summary = read("g2_formal_result.txt")
    bounded = {}
    for mode in (0, 1):
        name = f"ext_bmc_dual{mode}"
        config, log = read(name + ".sby"), read("sby_" + name + ".log")
        if ("mode bmc\ndepth 40" not in config or f"chparam -set DUAL {mode}" not in config
                or "abc bmc3" not in config or "No output asserted in 40 frames." not in log
                or "DONE (PASS, rc=0)" not in log or f"{name} exit=0" not in summary):
            raise ValueError(f"bounded log or configuration disagrees: {name}")
        bounded[f"DUAL={mode}"] = {"backend": "abc bmc3", "depth": 40, "status": "FORMAL_BOUNDED"}
    controls = {}
    for name, (prop, line) in MUTANTS.items():
        read(name + ".sby")
        log = read("sby_" + name + ".log")
        frame = re.search(r"was asserted in frame (\d+)", log)
        reference = next(text for text in summary.splitlines() if text.startswith(f"replay {name}: "))
        if (not frame or "DONE (FAIL, rc=2)" not in log or f"formal.sv:{line}." not in reference
                or "assert" not in harness.splitlines()[line - 1]):
            raise ValueError(f"mutant result or replay disagrees: {name}")
        controls[name] = {"status": "MUTANT_DETECTED", "frame": int(frame[1]), "assertion": prop, "source_line": line}
    pdr = {}
    for mode in (0, 1):
        name = f"ext_prove_dual{mode}"
        config, log = read(name + ".sby"), read("sby_" + name + ".log")
        timed_out = f"{name} exit=124" in summary and "external termination" in log
        aborted = f"{name} STOPPED by operator" in summary
        if ("mode prove" not in config or "abc pdr" not in config or "DONE (" in log
                or not (timed_out or aborted)):
            raise ValueError(f"unbounded result is outside the recorded scope: {name}")
        pdr[f"DUAL={mode}"] = {"status": "TIMED_OUT" if timed_out else "ABORTED",
                              "termination_in_raw_log": "external termination" in log}
    result = {"run_id": run_id, "exit": 0, "source_commit": COMMIT, "evidence_level": "FORMAL_BOUNDED",
              "scope": "Read-only audit of upstream formal configuration, outcomes and mutant replay summaries",
              "assumptions": assumptions, "bounded": bounded, "controls": controls, "unbounded": pdr,
              "limitation": "No explicit cover in the committed harness. Logs and replay summaries were audited, not re-executed.",
              "files_sha256": {path.name: sha(path.read_bytes()) for path in output.iterdir()}}
    (output / "receipt.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(run_id)


if __name__ == "__main__":
    main()
