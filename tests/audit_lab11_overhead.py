"""Independent check of the LAB11 overhead records collected by the hardware G10b work (ADR-0037).

LAB11 was PARTIAL because the G10 records had no per-job L1, per-region bytes or stack high-water. The hardware
collected them in G10b with a counter-instrumented copy of the testbench (lab11.svh): all 720 frozen ECG cells and a
15-cell speech supplement (owner decision 2026-12-21: 15 cells instead of 90). This script does not use the hardware
analyze.py or its summaries as an oracle. It:

- binds every raw cell to the pinned raw_cells.sha256 of each run (hardware commit PIN);
- checks every OK cell has one overhead entry per checked hop, one L1 value per job, imem/dmem/scratch read and
  written bytes, and a stack peak; and that failures are recorded, not dropped;
- recomputes the per-configuration medians of the warm hops and compares them with the tables in G10B_REPORT.md;
- for the speech cells, checks that per-hop L2, L0 and classes equal the frozen G10 records archived in this repository
  (k5-g10-audit-20261212T062506Z-794d17ec), so the instrumented testbench did not change timing or results.
"""
import argparse
import hashlib
import io
import json
import os
import re
import statistics
import subprocess
import sys
import tarfile
import uuid
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DRIVE = Path("E:/Codex") if os.name == "nt" else Path("/mnt/e/Codex")
HW = DRIVE / "Fault_V2_Diamond" / "fault-v"
DATA = DRIVE / "Fault_V2_Diamond" / "data" / "derived" / "g10b"
PIN = "3b79424"
RUNS = {
    "ecg": ("v2/evidence/runs/g10b_frozen_20261221T015517Z_2f2a079", DATA / "frozen" / "runs", 720),
    "speech": ("v2/evidence/runs/g10b_speech_subset_20261221T110007Z_9fcd36c",
               DATA / "speech_supplement_subset" / "runs", 15),
}
G10_RECORDS = ROOT / "evidence" / "k5-g10-audit-20261212T062506Z-794d17ec" / "records.tar.gz"
WARMUP = 3


def git(*args):
    return subprocess.run(["git", "-C", str(HW), *args], check=True, capture_output=True).stdout


def sha(data):
    return hashlib.sha256(data).hexdigest()


def load(run, raw, expected):
    pinned = {}
    for line in git("show", f"{PIN}:{run}/raw_cells.sha256").decode().splitlines():
        digest, name = line.split(maxsplit=1)
        pinned[name.lstrip("*")] = digest
    files = sorted(raw.glob("*.json"))
    if {f.name for f in files} != set(pinned) or len(pinned) != expected:
        raise ValueError(f"{run}: {len(files)} raw files, {len(pinned)} pinned, {expected} expected")
    cells = {}
    for f in files:
        data = f.read_bytes()
        if sha(data) != pinned[f.name]:
            raise ValueError(f"{f.name}: hash differs from raw_cells.sha256")
        cells[f.stem] = json.loads(data)
    return cells


def check_cell(name, cell, problems):
    if cell["status"] != "OK":
        return False
    lab = cell.get("lab11")
    n = cell["hops_checked"]
    if not cell["exact"] or cell["hops_ok"] != n or cell["errors"]:
        problems.append(f"{name}: OK cell not exact")
    if not isinstance(lab, list) or len(lab) != n or len(cell["l2"]) != n:
        problems.append(f"{name}: {0 if lab is None else len(lab)} overhead entries for {n} hops")
        return False
    for h, (entry, jobs) in enumerate(zip(lab, cell["jobs"])):
        if len(entry["l1"]) != jobs or any(len(x) != 2 or x[1] <= 0 for x in entry["l1"]):
            problems.append(f"{name} hop {h}: {len(entry['l1'])} L1 values for {jobs} jobs")
        b = entry["bytes"]
        if set(b) != {"imem", "dmem", "scratch"} or any(set(v) != {"read", "written"} or min(v.values()) < 0
                                                         for v in b.values()):
            problems.append(f"{name} hop {h}: region bytes incomplete")
        if not isinstance(entry["stack_peak_bytes"], int) or entry["stack_peak_bytes"] <= 0:
            problems.append(f"{name} hop {h}: no stack peak")
    return True


def medians(cells, key):
    groups = {}
    for cell in cells.values():
        if cell["status"] != "OK":
            continue
        g = groups.setdefault(key(cell), {"dmem": [], "scratch": [], "imem": [], "stack": [], "l2": []})
        for entry, l2 in list(zip(cell["lab11"], cell["l2"]))[WARMUP:]:
            b = entry["bytes"]
            g["dmem"].append(b["dmem"]["read"] + b["dmem"]["written"])
            g["scratch"].append(b["scratch"]["read"] + b["scratch"]["written"])
            g["imem"].append(b["imem"]["read"])
            g["l2"].append(l2)
        g["stack"].append(max(e["stack_peak_bytes"] for e in cell["lab11"]))
    return {k: {"dmem": statistics.median(v["dmem"]), "scratch": statistics.median(v["scratch"]),
                "imem": statistics.median(v["imem"]), "stack": max(v["stack"]), "l2": statistics.median(v["l2"])}
            for k, v in groups.items()}


def report_tables():
    text = git("show", f"{PIN}:v2/benchmarks/g10b/G10B_REPORT.md").decode()
    num = lambda s: float(s.replace(",", ""))
    ecg = {}
    for m in re.finditer(r"^\| (flat|gap) \| (\d+) \| (B\d+) \| ([\d,]+) \| ([\d,]+) \| ([\d,]+) \| (\d+) \|$", text, re.M):
        ecg[(m[1], int(m[2]), m[3])] = dict(zip(("dmem", "scratch", "imem", "stack"), map(num, m.groups()[3:])))
    speech = {}
    for m in re.finditer(r"^\| (B\d+) \| ([\d,]+) \| ([\d,]+) \| ([\d,]+) \| ([\d,]+) \| (\d+) \|$", text, re.M):
        speech[m[1]] = dict(zip(("l2", "dmem", "scratch", "imem", "stack"), map(num, m.groups()[1:])))
    return ecg, speech


def g10_records():
    out = {}
    with tarfile.open(G10_RECORDS) as t:
        for m in t.getmembers():
            if m.isfile() and "kws10_primary_flat_256_speech_test" in m.name:
                out[Path(m.name).stem] = json.load(t.extractfile(m))
    return out


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", action="store_true")
    args = parser.parse_args()
    problems, result = [], {}
    ecg = load(*RUNS["ecg"])
    speech = load(*RUNS["speech"])
    counts = {}
    for label, cells in (("ecg", ecg), ("speech", speech)):
        ok = sum(check_cell(n, c, problems) for n, c in cells.items())
        status = {}
        for c in cells.values():
            status[c["status"]] = status.get(c["status"], 0) + 1
        counts[label] = {"cells": len(cells), "ok_with_overhead": ok, "status": status,
                         "hops": sum(len(c["lab11"]) for c in cells.values() if c["status"] == "OK")}
    want_ecg, want_speech = report_tables()
    got_ecg = medians(ecg, lambda c: (c["model"].split("_")[1], c["hop"], c["config"]))
    got_speech = medians(speech, lambda c: c["config"])
    compared = 0
    for k, want in want_ecg.items():
        for f, v in want.items():
            compared += 1
            if got_ecg[k][f] != v:
                problems.append(f"ECG {k} {f}: report {v}, recomputed {got_ecg[k][f]}")
    notes = []
    for k, want in want_speech.items():
        cs = [c for c in speech.values() if c["config"] == k]
        all_hops = statistics.median(statistics.median(c["l2"]) for c in cs)
        warm = statistics.median(statistics.median(c["l2"][WARMUP:]) for c in cs)
        got_speech[k]["l2_unit_medians_all_hops"] = all_hops
        got_speech[k]["l2_unit_medians_warm"] = warm
        for f, v in want.items():
            compared += 1
            if f == "l2":
                # The hardware summary labels this a warm value, but it is the median of per-unit medians over all
                # hops (warm-up included). Supplementary, not a decision row: recorded as a note, still checked.
                if v != all_hops:
                    problems.append(f"speech {k} l2: report {v}, unit medians {all_hops}")
                elif v != warm:
                    notes.append(f"speech {k} L2 {v:g} in G10B_REPORT includes the 3 warm-up hops; warm value is "
                                 f"{warm:g} (median of unit medians), {got_speech[k]['l2']:g} pooled")
                continue
            if got_speech[k][f] != v:
                problems.append(f"speech {k} {f}: report {v}, recomputed {got_speech[k][f]}")
    if len(want_ecg) != 12 or len(want_speech) != 3:
        problems.append(f"report tables parsed {len(want_ecg)} ECG and {len(want_speech)} speech rows")
    frozen = g10_records()
    hops_equal = 0
    for name, cell in speech.items():
        ref = frozen.get(name)
        if ref is None or ref["status"] != "OK":
            problems.append(f"{name}: no OK frozen G10 record")
            continue
        for f in ("l2", "l0", "cls"):
            if cell[f] != ref[f]:
                problems.append(f"{name}: {f} differs from the frozen G10 record")
        hops_equal += len(cell["l2"])
    result = {
        "run_id": None, "exit": int(bool(problems)), "evidence_level": "SIM",
        "upstream_commit": git("rev-parse", PIN).decode().strip(),
        "method": "raw cells bound to the pinned raw_cells.sha256; own completeness checks and medians; speech cells "
                  "compared with the frozen G10 records archived in k5-g10-audit-20261212T062506Z-794d17ec; the "
                  "hardware analyze.py and summaries are not used",
        "counts": counts, "report_values_compared": compared, "speech_hops_equal_to_frozen_g10": hops_equal,
        "recomputed_ecg": {f"{k[0]}_{k[1]}_{k[2]}": v for k, v in sorted(got_ecg.items())},
        "recomputed_speech": got_speech, "notes": notes, "problems": problems,
    }
    if args.out:
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        result["run_id"] = f"k8-lab11-overhead-audit-{stamp}-{uuid.uuid4().hex[:8]}"
        out = ROOT / "evidence" / result["run_id"]
        out.mkdir(parents=True)
        (out / "receipt.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: result[k] for k in ("counts", "report_values_compared",
                                             "speech_hops_equal_to_frozen_g10", "notes", "problems", "exit", "run_id")},
                     indent=1))
    return result["exit"]


if __name__ == "__main__":
    sys.exit(main())
