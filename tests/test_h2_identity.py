"""release-check's core H2 identity gate (ADR 0032): the real lock passes; each tampering is refused."""
import hashlib
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "packages/fault-lab"))
from release_check import h2_identity_issue  # noqa: E402

LOCK = json.loads((ROOT / "contracts/h2_identity.lock.json").read_bytes())


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


class H2IdentityTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        (self.tmp / "contracts").mkdir()
        (self.tmp / "docs/adr").mkdir(parents=True)
        shutil.copy(ROOT / LOCK["decision_record"], self.tmp / LOCK["decision_record"])
        run = self.tmp / "evidence" / LOCK["audit_run_id"]
        run.mkdir(parents=True)
        self.receipt = json.loads((ROOT / "evidence" / LOCK["audit_run_id"] / "receipt.json").read_bytes())
        self.write(self.receipt, LOCK)

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def write(self, receipt, lock, fix_hash=True):
        raw = json.dumps(receipt).encode()
        (self.tmp / "evidence" / LOCK["audit_run_id"] / "receipt.json").write_bytes(raw)
        lock = dict(lock, audit_receipt_sha256=sha(raw)) if fix_hash else lock
        (self.tmp / "contracts/h2_identity.lock.json").write_text(json.dumps(lock))

    def issue(self):
        return h2_identity_issue(self.tmp, sha, json.loads)

    def test_real_lock_passes(self):
        self.assertIsNone(h2_identity_issue(ROOT, sha, json.loads))
        self.assertIsNone(self.issue())

    def test_missing_lock_blocks(self):
        (self.tmp / "contracts/h2_identity.lock.json").unlink()
        self.assertEqual(self.issue(), "CORE_H2_IDENTITY_REQUIRED")

    def test_missing_decision_blocks(self):
        (self.tmp / LOCK["decision_record"]).unlink()
        self.assertEqual(self.issue(), "CORE_H2_DECISION_MISSING")

    def test_receipt_hash_mismatch_blocks(self):
        self.write(self.receipt, LOCK, fix_hash=False)
        self.assertEqual(self.issue(), "CORE_H2_AUDIT_HASH_MISMATCH")

    def test_failed_audit_blocks(self):
        self.write(dict(self.receipt, exit=1), LOCK)
        self.assertEqual(self.issue(), "CORE_H2_AUDIT_FAILED")

    def test_other_commit_blocks(self):
        self.write(self.receipt, dict(LOCK, hardware_commit="0f6884d"))
        self.assertEqual(self.issue(), "CORE_H2_COMMIT_MISMATCH")

    def test_other_gds_blocks(self):
        artifacts = dict(LOCK["artifacts_sha256"])
        artifacts["runs/so2/final/gds/fault_v_asic_top.gds"] = "0" * 64
        self.write(self.receipt, dict(LOCK, artifacts_sha256=artifacts))
        self.assertEqual(self.issue(), "CORE_H2_ARTIFACT_MISMATCH")


if __name__ == "__main__":
    unittest.main()
