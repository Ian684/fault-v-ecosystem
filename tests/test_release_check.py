"""Release-check decisions on synthetic ledgers (REL02 findings R2 and R6)."""
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "packages/fault-lab"))
from release_check import EXTERNAL_BLOCKERS, audit, decide


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


LOCKS = {"fv1-asic-core": {"hardware_commit": "pin", "contract_sha256": "contract"}}


def row(ident, status="PASS", ids="run-a", hashes="h"):
    return {"id": ident, "tier": "E", "status": status, "evidence_ids": ids, "artifact_hashes": hashes,
            "command": "cmd", "reviewer": "reviewer"}


class DecideTests(unittest.TestCase):
    def setUp(self):
        self.good = {"run_id": "run-a", "exit": 0, "files_sha256": {"out.txt": "x"}}

    def test_candidate_only_when_every_required_row_passes_and_no_external_blocker(self):
        status, blockers = decide([row("AA01"), row("AA02")], {("run-a", "h"): self.good}, LOCKS, {})
        self.assertEqual((status, blockers), ("RELEASE_CANDIDATE", {}))

    def test_one_partial_row_blocks(self):
        status, blockers = decide([row("AA01"), row("AA02", "PARTIAL")], {("run-a", "h"): self.good}, LOCKS, {})
        self.assertEqual((status, blockers), ("RELEASE_BLOCKED", {"AA02": "PARTIAL"}))

    def test_default_external_inputs_block(self):
        status, blockers = decide([row("AA01")], {("run-a", "h"): self.good}, LOCKS, EXTERNAL_BLOCKERS)
        self.assertEqual(status, "RELEASE_BLOCKED")
        self.assertEqual(blockers, EXTERNAL_BLOCKERS)

    def test_failed_receipt_in_pass_row_blocks(self):
        failed = {**self.good, "exit": 1}
        status, blockers = decide([row("AA01")], {("run-a", "h"): failed}, LOCKS, {})
        self.assertEqual(blockers, {"AA01": "FAILED_RECEIPT"})

    def test_unverified_receipt_is_missing_raw_evidence(self):
        status, blockers = decide([row("AA01")], {}, LOCKS, {})
        self.assertEqual((status, blockers), ("RELEASE_BLOCKED", {"AA01": "MISSING_RAW_EVIDENCE"}))


class AuditTests(unittest.TestCase):
    def test_missing_raw_file_is_reported_and_tampered_file_still_raises(self):
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            folder = base / "run-a"
            folder.mkdir()
            (folder / "out.txt").write_bytes(b"data")
            receipt = json.dumps({"run_id": "run-a", "exit": 0,
                                  "files_sha256": {"out.txt": sha(b"data")}}).encode()
            (folder / "receipt.json").write_bytes(receipt)
            ledger = [row("AA01", hashes=sha(receipt))]
            result, checked = audit(ledger, base, sha, json.loads)
            self.assertEqual(len(checked), 1)
            self.assertNotIn("missing_raw_evidence", result)
            (folder / "out.txt").write_bytes(b"changed")
            with self.assertRaises(ValueError):
                audit(ledger, base, sha, json.loads)
            (folder / "out.txt").unlink()
            result, checked = audit(ledger, base, sha, json.loads)
            self.assertEqual(checked, {})
            self.assertEqual(result["missing_raw_evidence"], {"run-a": "out.txt"})
            self.assertEqual(decide(ledger, checked, LOCKS, {})[1], {"AA01": "MISSING_RAW_EVIDENCE"})


if __name__ == "__main__":
    unittest.main()
