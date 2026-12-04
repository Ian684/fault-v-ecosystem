"""Reconcile the Zmmul B3 summaries with the locally captured XSim logs."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import re
from statistics import median
from uuid import uuid4

from audit_b4 import digest, read_stable

ROOT = Path(__file__).resolve().parents[2]
COMMIT = "1a5fb2f3e08eb6656a807c0a27aec3938c488689"


def audit(raw, summary):
    log = raw.decode("utf-8")
    windows = [tuple(map(int, row)) for row in re.findall(
        r"^WIN (\d+) cycles=(\d+) at=(\d+) retired=(\d+)\s*$", log, re.MULTILINE)]
    outputs = [tuple(map(int, row)) for row in re.findall(r"^OUT (\d+) (-?\d+)\s*$", log, re.MULTILINE)]
    stops = [tuple(map(int, row)) for row in re.findall(
        r"^HALT cause=(\d+) status=(\d+) cycles=(\d+) retired=(\d+) .*?$", log, re.MULTILINE)]
    planned = summary["windows"]
    if (type(planned) is not int or not 1 <= len(windows) <= planned
            or [row[0] for row in windows] != list(range(len(windows)))
            or [row[0] for row in outputs] != list(range(planned))
            or len(summary["expected"]) != planned or len(stops) != 1
            or len(re.findall(r"^DONE\s*$", log, re.MULTILINE)) != 1):
        raise ValueError("B3 log has incomplete or invalid result records")
    cause, status, cycles, retired = stops[0]
    elapsed, last_retired = 0, 0
    for _, duration, at, cumulative_retired in windows:
        if duration <= 0 or elapsed + duration != at or cumulative_retired <= last_retired:
            raise ValueError("B3 window totals are inconsistent")
        elapsed, last_retired = at, cumulative_retired
    durations = [row[1] for row in windows]
    labels = [row[1] for row in outputs]
    agreements = [left == right for left, right in zip(labels, summary["expected"], strict=True)]
    count = len(windows)
    completed_agreement = sum(agreements[:count])
    steady = median(durations[1:]) if len(durations) > 1 else None
    expected_verdict = "PASS" if (cause, status) == (9, 1) and count == planned and completed_agreement == planned else "FAIL"
    if (elapsed > cycles or last_retired > retired or labels != summary["got"] or durations != summary["per_window_cycles"]
            or steady != summary["steady_median_cycles"] or sum(agreements) != summary["class_agreement"]
            or (cause, status, cycles, retired) != tuple(summary[name] for name in
                                                       ("halt_cause", "status", "total_cycles", "retired"))
            or summary["verdict"] != expected_verdict):
        raise ValueError("B3 committed summary does not match the capture")
    return {"verdict": expected_verdict, "timeout": bool(re.search(r"^TIMEOUT\s*$", log, re.MULTILINE)),
            "planned_windows": planned, "completed_windows": count, "completed_label_agreement": completed_agreement,
            "cold_cycles": durations[0], "median_warm_completed_cycles": steady, "total_cycles": cycles,
            "retired": retired}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--hardware", required=True, type=Path)
    args = parser.parse_args()
    from subprocess import check_output

    run_id = datetime.now(timezone.utc).strftime("k5-b3-audit-%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    out = ROOT / "evidence" / run_id
    out.mkdir()
    results = {}
    files = {}
    for model in ("flat", "gap"):
        for mode in ("DENSE", "STREAM"):
            name = f"fv2_fw_b1_plain_MODE_{mode}"
            git_name = f"{model}_result_{name}.json"
            summary = check_output(["git", "-C", str(args.hardware), "show",
                                    f"{COMMIT}:v2/evidence/g3/b3/{git_name}"], timeout=30)
            folder = args.hardware / "v2/fpga/fw_v1/build" / model / "zmmul"
            log_name = f"{model}_{mode}.stdout"
            raw = read_stable(folder / f"xsim_{name}.log")
            result = audit(raw, json.loads(summary))
            images = {ext: digest(read_stable(folder / f"{name}.{ext}.hex")) for ext in ("imem", "dmem")}
            results[f"{model}_{mode.lower()}"] = {**result, "observed_image_sha256": images}
            for filename, contents in ((git_name, summary), (log_name, raw)):
                (out / filename).write_bytes(contents)
                files[filename] = digest(contents)
    receipt = {"run_id": run_id, "exit": 0, "source_commit": COMMIT, "evidence_level": "SIM",
               "scope": "Committed summaries cross-checked with observed local logs; class labels are supplied, not recomputed",
               "image_scope": "Local image identities were observed during audit and are not bound by the archived summary",
               "results": results, "files_sha256": files}
    (out / "receipt.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps({"run_id": run_id, "results": results}))


if __name__ == "__main__":
    main()
