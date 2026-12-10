"""LAB09 run-schema census over every evidence run, with tamper controls on copies.

Writes evidence/k5-run-census-*/runs.jsonl (one record per run) and a receipt. The census itself must find no
BROKEN or INVALID run, and on copied runs it must flag: a modified artifact, a deleted artifact, a receipt whose
run_id names another folder, an artifact path that escapes its run, and an unknown evidence level.
Usage: python tests/run_run_census.py
"""
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import shutil
import sys
import tempfile
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "packages/fault-lab"))
from run_schema import census, classify  # noqa: E402

SAMPLE = "k7-v2-board-20261210T115444Z-447ef5c5"


def main():
    run_id = datetime.now(timezone.utc).strftime("k5-run-census-%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    evidence = ROOT / "evidence" / run_id
    evidence.mkdir()
    report = {"run_id": run_id, "exit": 1, "evidence_level": "HOST_TESTS",
              "scope": "run-schema census of every evidence run (append-only, no receipt rewritten) and tamper controls",
              "controls": {}}
    try:
        rows, totals = census(ROOT / "evidence", skip={run_id})
        (evidence / "runs.jsonl").write_text("".join(json.dumps(row, sort_keys=True) + "\n" for row in rows),
                                             encoding="utf-8", newline="\n")
        report["totals"] = totals
        bad = [row["run"] for row in rows if row["schema"] in ("BROKEN", "INVALID")]
        report["broken_or_invalid"] = bad
        with tempfile.TemporaryDirectory(dir=ROOT / ".tooling") as temp:
            def copy(name):
                target = Path(temp) / name / SAMPLE
                shutil.copytree(ROOT / "evidence" / SAMPLE, target)
                return target

            def edit_receipt(folder, change):
                receipt = json.loads((folder / "receipt.json").read_bytes())
                change(receipt)
                (folder / "receipt.json").write_text(json.dumps(receipt), encoding="utf-8")

            untouched = copy("untouched")
            modified = copy("modified")
            with (modified / "pu3_gap.jsonl").open("ab") as stream:
                stream.write(b"\n")
            deleted = copy("deleted")
            (deleted / "sdk.jsonl").unlink()
            renamed = copy("renamed")
            edit_receipt(renamed, lambda r: r.__setitem__("run_id", "k7-v2-board-other"))
            escaping = copy("escaping")
            edit_receipt(escaping, lambda r: r["files_sha256"].__setitem__("../outside.txt", "0" * 64))
            level = copy("level")
            edit_receipt(level, lambda r: r.__setitem__("evidence_level", "BOARD_VERIFIED_BY_VIBES"))
            cases = {"untouched copy": (untouched, "CONFORMING"), "modified artifact": (modified, "BROKEN"),
                     "deleted artifact": (deleted, "BROKEN"), "run_id names another folder": (renamed, "LEGACY"),
                     "artifact path escapes the run": (escaping, "BROKEN"), "unknown evidence level": (level, "LEGACY")}
            failures = []
            for label, (folder, wanted) in cases.items():
                got = classify(folder)
                report["controls"][label] = {"expected": wanted, "schema": got["schema"],
                                             "claim_citable": got.get("claim_citable"), "problems": got.get("problems")}
                if got["schema"] != wanted or (wanted != "CONFORMING" and got.get("claim_citable")):
                    failures.append(label)
        if bad:
            raise ValueError(f"broken or invalid runs: {bad}")
        if failures:
            raise ValueError(f"controls not detected: {failures}")
        report["exit"] = 0
    except (OSError, ValueError, KeyError) as error:
        report["error"] = str(error)
    report["files_sha256"] = {p.name: sha256(p.read_bytes()).hexdigest() for p in evidence.iterdir() if p.is_file()}
    (evidence / "receipt.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(run_id, report["exit"], report.get("error", ""), json.dumps(report.get("totals")))
    return report["exit"]


if __name__ == "__main__":
    raise SystemExit(main())
