"""Run schema census: classify every evidence run against the current run schema without rewriting it.

Evidence is append-only, so older receipts are not edited to the new schema. Instead each run gets one record in a
new census: whether its receipt conforms (run_id equals the folder, integer exit, an evidence level from the
vocabulary, artifact hashes that verify), is LEGACY (parseable but missing schema fields: it may not be cited by a
claim), or has NO_RECEIPT (a scratch or owner-record folder). Every listed artifact hash is re-checked, so a
modified or missing artifact anywhere under evidence/ is reported, as are failed runs (kept, never dropped).
"""
from hashlib import sha256
import json
from pathlib import Path

from evidence_index import LEVELS, receipt_level

# Levels that describe a run but cannot back a public claim (tests, contracts, owner records, mutants, snapshots).
RUN_ONLY_LEVELS = {"SIM_MUTANT", "FORMAL_REACHABILITY", "HOST", "HOST_TESTS", "CONTRACT", "OWNER_RECORD",
                   "ARCHIVE_AUDIT", "ARCHIVE_REVIEW", "ROUTE_WORKING_SNAPSHOT", "RTL", "BOARD"}


def classify(folder):
    record = {"run": folder.name}
    path = folder / "receipt.json"
    if not path.is_file():
        record.update(schema="NO_RECEIPT", files=sorted(p.name for p in folder.iterdir())[:20])
        return record
    raw = path.read_bytes()
    record["receipt_sha256"] = sha256(raw).hexdigest()
    try:
        receipt = json.loads(raw)
    except ValueError:
        record.update(schema="INVALID", problems=["receipt is not JSON"])
        return record
    if not isinstance(receipt, dict):
        record.update(schema="INVALID", problems=["receipt is not an object"])
        return record
    problems, artifacts = [], 0
    if receipt.get("run_id") != folder.name:
        problems.append("run_id differs from the folder")
    exit_code = receipt.get("exit")
    if type(exit_code) is not int:
        problems.append("exit is not an integer")
    # A sweep without its own level is described by the single level all its candidates share (as the claim index does).
    level = receipt_level(receipt)
    if level is None:
        problems.append("no evidence_level")
    elif level not in LEVELS and level not in RUN_ONLY_LEVELS:
        problems.append(f"unknown evidence_level {level}")
    broken = []
    for key in ("files_sha256", "logs_sha256"):
        listed = receipt.get(key) or {}
        if not isinstance(listed, dict):
            broken.append(f"{key} is not a map")
            continue
        for name, digest in listed.items():
            artifacts += 1
            target = (folder / name).resolve()
            if not target.is_relative_to(folder.resolve()):
                broken.append(f"{name}: escapes the run")
            elif not target.is_file():
                broken.append(f"{name}: missing")
            elif sha256(target.read_bytes()).hexdigest() != digest:
                broken.append(f"{name}: hash differs")
    if broken:
        schema = "BROKEN"
    elif not problems:
        schema = "CONFORMING" if level in LEVELS else "CONFORMING_RUN_ONLY"
    else:
        schema = "LEGACY"
    record.update(schema=schema, exit=exit_code if type(exit_code) is int else None, evidence_level=level,
                  claim_citable=schema == "CONFORMING" and exit_code == 0, artifacts_checked=artifacts,
                  problems=problems + broken)
    return record


def census(evidence_root, skip=()):
    rows = [classify(folder) for folder in sorted(Path(evidence_root).iterdir())
            if folder.is_dir() and folder.name not in skip]
    totals = {}
    for row in rows:
        totals[row["schema"]] = totals.get(row["schema"], 0) + 1
    failed = sum(1 for row in rows if row.get("exit") not in (None, 0))
    return rows, {"runs": len(rows), "by_schema": totals, "failed_runs_kept": failed,
                  "claim_citable": sum(1 for row in rows if row.get("claim_citable"))}
