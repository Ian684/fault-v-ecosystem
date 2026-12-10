import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "packages/fault-lab"))
sys.path.insert(0, str(ROOT))
from evidence_index import v2_linkage  # noqa: E402
from fv import read_json  # noqa: E402

LOCK = json.loads((ROOT / "contracts/target.lock.json").read_text(encoding="utf-8"))
ENTRY = LOCK["v2_targets"][0]


class V2LinkageTest(unittest.TestCase):
    def check(self, receipt, lock=LOCK):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "contracts").mkdir()
            (root / "contracts/target.lock.json").write_text(json.dumps(lock), encoding="utf-8")
            return v2_linkage(root, receipt, read_json)

    def receipt(self, **change):
        return {"target": ENTRY["id"], "contract_sha256": ENTRY["contract_sha256"],
                "hardware_commit": ENTRY["hardware_commit"], **change}

    def test_linked_receipt_reports_lock_status(self):
        self.assertEqual(self.check(self.receipt()), ENTRY["status"])

    def test_v1_receipts_are_out_of_scope(self):
        self.assertIsNone(self.check({"target": "fv1-asic-core"}))
        self.assertIsNone(self.check({}))

    def test_rejects_other_contract_commit_or_unlocked_target(self):
        for receipt in (self.receipt(contract_sha256="0" * 64), self.receipt(hardware_commit="f" * 40),
                        self.receipt(target="fv2-unknown")):
            with self.assertRaises(ValueError):
                self.check(receipt)

    def test_rejects_when_lock_moves_to_another_contract(self):
        moved = {**LOCK, "v2_targets": [{**ENTRY, "contract_sha256": "1" * 64}]}
        with self.assertRaises(ValueError):
            self.check(self.receipt(), moved)


if __name__ == "__main__":
    unittest.main()
