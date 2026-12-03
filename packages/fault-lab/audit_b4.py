"""Audit completed PicoRV32 pilot summaries against their recorded RTL logs."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
from statistics import median
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[2]


def audit(log, summary):
    n = summary["windows"]
    if type(n) is not int or n < 2:
        raise ValueError("invalid pilot window count")
    windows = [(int(i), int(cycles), int(end)) for i, cycles, end in re.findall(
        r"^WIN (\d+) cycles=(\d+) at=(\d+)\s*$", log, re.MULTILINE)]
    outputs = [(int(i), int(label)) for i, label in re.findall(
        r"^OUT (\d+) (-?\d+)\s*$", log, re.MULTILINE)]
    halt = re.findall(r"^HALT trap=(\d+) status=(\d+) cycles=(\d+) bad_access=(\d+)\s*$",
                      log, re.MULTILINE)
    if ([index for index, _, _ in windows] != list(range(n))
            or [index for index, _ in outputs] != list(range(n))
            or len(halt) != 1 or len(re.findall(r"^DONE\s*$", log, re.MULTILINE)) != 1):
        raise ValueError("missing, duplicate or out-of-order RTL result")
    trap, status, total, bad = (int(x) for x in halt[0])
    end_before = 0
    for _, cycles, end in windows:
        if cycles <= 0 or end-end_before != cycles:
            raise ValueError("RTL per-window and cumulative cycles disagree")
        end_before = end
    if trap != 1 or status != 1 or bad != 0 or total < end_before:
        raise ValueError("RTL execution did not end with the expected trap and status")
    labels = [label for _, label in outputs]
    cycles = [cycle for _, cycle, _ in windows]
    steady = median(cycles[1:])
    if (summary["verdict"] != "PASS" or labels != summary["got"] or labels != summary["expected"]
            or cycles != summary["per_window_cycles"] or steady != summary["steady_median_cycles"]
            or total != summary["total_cycles"] or bad != summary["bad_access"] or n != summary["class_agreement"]):
        raise ValueError("summary differs from raw log or its expected-label list")
    images = sorted(set(re.findall(r"\$readmemh\([^)]*/([^/()]+\.(?:imem|dmem)\.hex)\)", log)))
    return {"model_name_reported":summary["model"],"hop":summary["hop"],"windows":n,
            "agreement_with_supplied_labels":n,"cold_cycles":cycles[0],"steady_median_cycles":steady,
            "total_cycles":total,"images_named_in_raw_log":images}


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def read_stable(path):
    before = path.stat()
    raw = path.read_bytes()
    after = path.stat()
    if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
        raise ValueError(f"B4 source changed during the audit: {path.name}")
    return raw


def main():
    cli = argparse.ArgumentParser()
    cli.add_argument("--results", type=Path, required=True)
    args = cli.parse_args()
    checked = []
    artifacts = {}
    for item in sorted(args.results.glob("result_b4_*.json")):
        raw_summary = read_stable(item)
        summary = json.loads(raw_summary)
        mode = item.stem.removeprefix("result_b4_")
        log_file = item.with_name(f"b4_{mode}.log")
        raw_log = read_stable(log_file)
        result = audit(raw_log.decode("utf-8"), summary)
        artifacts[item.name] = raw_summary
        artifacts[log_file.name] = raw_log
        result.update(mode=mode, log_sha256=digest(raw_log), summary_sha256=digest(raw_summary),
                      observed_image_sha256={name:digest(read_stable(item.parent/name))
                                            for name in result["images_named_in_raw_log"]
                                            if (item.parent/name).is_file()})
        checked.append(result)
    if not checked:
        cli.error("no completed B4 result summaries found")
    run_id = datetime.now(timezone.utc).strftime("b4-audit-%Y%m%dT%H%M%SZ-")+uuid4().hex[:8]
    directory = ROOT/"evidence"/run_id
    directory.mkdir()
    for name, raw in artifacts.items():
        (directory/name).write_bytes(raw)
    report = {"run_id":run_id,"exit":0,"evidence_level":"SIM",
              "boundary":"Pilot raw-log arithmetic audit with external supplied labels; no independent oracle or benchmark promotion",
              "source_artifact_note":"Observed image hashes came from existing files. Raw logs name images but do not bind their hashes.",
              "results":checked,"files_sha256":{name:digest(raw) for name,raw in artifacts.items()}}
    (directory/"receipt.json").write_text(json.dumps(report,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(report,indent=2))


if __name__=="__main__":
    main()
