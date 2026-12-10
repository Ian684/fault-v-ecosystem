"""Check the real claims index and preserve rejected claim controls."""
import csv
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import sys
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fv import ROOT, read_json, sha


def main():
    run_id = datetime.now(timezone.utc).strftime("k5-evidence-index-%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    folder = ROOT / "evidence" / run_id
    folder.mkdir()
    positives = [sys.executable, "-B", str(ROOT / "fv.py"), "lab", "evidence", "verify"]
    proc = subprocess.run(positives, cwd=ROOT, capture_output=True, check=True, timeout=20)
    (folder / "index.stdout").write_bytes(proc.stdout)
    report = read_json(proc.stdout)
    with (ROOT / "docs/research/CLAIMS.csv").open(encoding="utf-8", newline="") as stream:
        reader = csv.DictReader(stream)
        rows, fields = list(reader), reader.fieldnames
    if set(report["claims"]) != {row["claim_id"] for row in rows} or report["status"] != "VERIFIED":
        raise ValueError("the live claim index disagrees with the ledger")
    failed = "k5-sweep-20261204T115417Z-e5499cbf"
    first = rows[0]
    controls = {
        "duplicate": [*rows, first],
        "empty": [],
        "physical-level": [{**first, "evidence_level": "BOARD_MEASURED"}, *rows[1:]],
        "missing-scope": [{**first, "scope": ""}, *rows[1:]],
        "path": [{**first, "run_id": "../evidence"}, *rows[1:]],
        "receipt-hash": [{**first, "receipt_sha256": "0" * 64}, *rows[1:]],
        "actual-timeout": [{**first, "run_id": failed, "receipt_sha256": sha(
            (ROOT / "evidence" / failed / "receipt.json").read_bytes())}, *rows[1:]],
    }
    archived = next(row for row in rows if row["evidence_level"] == "BOARD_RECORD_REVIEW")
    controls["archive-as-live"] = [
        {**row, "evidence_level": "BOARD_MEASURED"} if row is archived else row for row in rows
    ]
    v2 = next(row for row in rows if row["claim_id"].startswith("V2-"))
    failed_v2 = "k7-v2-sdk-20261210T095930Z-0e088c7c"
    controls["v2-failed-run"] = [{**v2, "run_id": failed_v2, "receipt_sha256": sha(
        (ROOT / "evidence" / failed_v2 / "receipt.json").read_bytes())} if row is v2 else row for row in rows]
    controls["v2-sim-as-board"] = [{**row, "evidence_level": "BOARD_MEASURED"} if row is v2 else row for row in rows]
    rejected = {}
    for name, data in controls.items():
        path = folder / f"{name}.csv"
        with path.open("w", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=fields, lineterminator="\n")
            writer.writeheader()
            writer.writerows(data)
        run = subprocess.run([*positives, "--claims", str(path)], cwd=ROOT, capture_output=True, timeout=20)
        (folder / f"{name}.stderr").write_bytes(run.stderr)
        rejected[name] = run.returncode
    code = int(any(value != 1 for value in rejected.values()))
    receipt = {"run_id": run_id, "exit": code, "evidence_level": "HOST_TESTS", "claims_sha256": sha((ROOT / "docs/research/CLAIMS.csv").read_bytes()),
               "claims": list(report["claims"]), "rejection_codes": rejected,
               "files_sha256": {path.name: sha(path.read_bytes()) for path in folder.iterdir()}}
    (folder / "receipt.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(run_id)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
