"""Capture the independent archived H0/H1 comparison and tamper controls."""
import argparse
import json
from datetime import datetime, timezone
from pathlib import Path
import subprocess
import sys
from uuid import uuid4

from run_rtl import ROOT, sha

sys.path.insert(0, str(ROOT / "packages/fault-lab"))
from ppa import FILES, read_reports, verify


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--hardware", required=True, type=Path)
    args = parser.parse_args()
    run = datetime.now(timezone.utc).strftime("k5-ppa-audit-%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    folder = ROOT / "evidence" / run
    folder.mkdir()
    original = read_reports(args.hardware)
    for name, raw in original.items():
        path = folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)
    cli_output = subprocess.check_output([sys.executable, "-B", str(ROOT / "fv.py"), "lab", "ppa",
                                         "--hardware", str(args.hardware)], cwd=ROOT)
    (folder / "audit.stdout").write_bytes(cli_output)
    summary = json.loads(cli_output)
    if summary["verified_fields"] < 20 or summary != verify(original):
        raise ValueError("the CLI audit did not independently check enough fields")
    controls = [
        ("die-area", 0, ("area_um2", "die__area", "H0"), 1),
        ("sram-area", 1, ("design__instance__area__macros",), 1),
        ("macro-count", 2, ("design__instance__count__macros",), 17),
        ("missing-row", 0, ("instance_counts", "padcells"), None),
        ("instance-delta", 0, ("instance_counts", "stdcell", "delta_pct"), 120),
        ("nonzero-percent-on-zero", 0, ("area_um2", "instance__area__padcells", "delta_pct"), 0),
        ("setup-raw", 3, ("timing_slacks_ns", "min_tt_025C_1v80", "setup"), -1),
        ("hold-corner-missing", 4, ("timing", "hold_ws_ns", "nom_tt_025C_1v80"), None),
        ("fmax-table", 0, ("fmax_MHz", "max_tt_025C_1v80", "H1"), 80),
        ("nonfinite", 2, ("design__die__area",), "NaN"),
        ("pvt", 4, ("conditions", "PVT"), "SS 125C 1.6V"),
        ("power-rc", 4, ("conditions", "RC_power"), "min"),
        ("clock", 4, ("conditions", "clock_MHz"), 50),
        ("sdc-digest", 4, ("candidate", "SDC_sha256"), "0" * 64),
        ("h0-core-link", 7, ("gate_report_sha256", "final_core_verified"), "0" * 64),
        ("h1-layout-link", 9, ("filled_ODB_sha256",), "0" * 64),
        ("h1-core-lvs", 4, ("checks", "core_lvs", "design__lvs_error__count"), 1),
        ("h1-antenna", 4, ("checks", "antenna_violating_nets"), 1),
        ("h1-power-window", 4, ("power", "mixed", "window_us"), 1),
        ("h1-power-unit", 4, ("power", "mixed", "total_mW"), 33833.95),
        ("h1-energy", 4, ("power", "mixed", "energy_nJ"), 100),
    ]
    rejected = {}
    for label, index, path, value in controls:
        name = FILES[index]
        document = json.loads(original[name])
        row = document
        for key in path[:-1]:
            row = row[key]
        if value is None:
            del row[path[-1]]
        else:
            row[path[-1]] = value
        candidate = {**original, name: json.dumps(document).encode("utf-8")}
        try:
            verify(candidate)
        except (KeyError, ValueError) as exc:
            rejected[label] = {"source": name, "path": path, "operation": "delete" if value is None else "replace",
                               "value": value, "error": str(exc)}
        else:
            raise ValueError(f"PPA audit accepted control: {label}")
    receipt = {"run_id": run, "exit": 0, "scope": "Archived H0/H1 report audit, no new layout or power execution",
               "hardware_commit": summary["hardware_commit"], "verified_fields": summary["verified_fields"],
               "rejected_controls": rejected,
               "files_sha256": {p.relative_to(folder).as_posix(): sha(p.read_bytes())
                                for p in folder.rglob("*") if p.is_file()}}
    (folder / "receipt.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps({"run_id": run, "verified_fields": summary["verified_fields"], "rejected": len(rejected)}))


if __name__ == "__main__":
    main()
