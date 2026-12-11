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

    def v2_board(self, **change):
        receipt = {"run_id": "run-a", "exit": 0, "evidence_level": "BOARD_MEASURED", "target": "fv2-pynq-k4_75",
                   "hardware_commit": "pin2", "contract_sha256": "c2", "board": {"runner_sha256": "a" * 64},
                   "cases": {"sdk": {"identity": [0xF2B00100, 4, 0x90083128]}}, "files_sha256": {"sdk.jsonl": "x"}}
        receipt.update(change)
        return receipt

    def test_v2_board_receipt_needs_per_case_raw_jsonl_and_identity(self):
        locks = {**LOCKS, "fv2-pynq-k4_75": {"hardware_commit": "pin2", "contract_sha256": "c2"}}
        cases = {"valid": (self.v2_board(), {}),
                 "missing case JSONL": (self.v2_board(files_sha256={"other.jsonl": "x"}), {"AA01": "INVALID_PHYSICAL_PROVENANCE"}),
                 "no identity": (self.v2_board(cases={"sdk": {}}), {"AA01": "INVALID_PHYSICAL_PROVENANCE"}),
                 "no runner hash": (self.v2_board(board={}), {"AA01": "INVALID_PHYSICAL_PROVENANCE"}),
                 "mock": (self.v2_board(mock=True), {"AA01": "INVALID_PHYSICAL_PROVENANCE"}),
                 "stale contract": (self.v2_board(contract_sha256="old"), {"AA01": "STALE_TARGET_RECEIPT"})}
        for label, (receipt, wanted) in cases.items():
            with self.subTest(label):
                self.assertEqual(decide([row("AA01")], {("run-a", "h"): receipt}, locks, {})[1], wanted)

    def test_v2_board_control_receipt_needs_runner_hash_raw_jsonl_and_pass_verdicts(self):
        locks = {**LOCKS, "fv2-pynq-k4_75": {"hardware_commit": "pin2", "contract_sha256": "c2"}}
        base = {"run_id": "run-a", "exit": 0, "evidence_level": "BOARD_MEASURED", "target": "fv2-pynq-k4_75",
                "board": {"runner_sha256": "a" * 64}, "files_sha256": {"runner.jsonl": "x"}}
        multi = {**base, "files_sha256": {"deadline.jsonl": "x"},
                 "controls": {"deadline": {"verdict": "PASS", "after": {"verdict": "PASS"}}}}
        bad = "INVALID_PHYSICAL_PROVENANCE"
        cases = {"single control": ({**base, "control": "altered bitstream", "verdict": "PASS"}, {}),
                 "several controls": (multi, {}),
                 "single control failed": ({**base, "control": "x", "verdict": "FAIL"}, {"AA01": bad}),
                 "no runner hash": ({**base, "control": "x", "verdict": "PASS", "board": {}}, {"AA01": bad}),
                 "no raw JSONL": ({**base, "control": "x", "verdict": "PASS", "files_sha256": {"a.txt": "x"}},
                                  {"AA01": bad}),
                 "follow-up run failed": ({**multi, "controls": {"d": {"verdict": "PASS", "after": {"verdict": "FAIL"}}}},
                                          {"AA01": bad}),
                 "empty controls": ({**multi, "controls": {}}, {"AA01": bad}),
                 "mock": ({**base, "control": "x", "verdict": "PASS", "mock": True}, {"AA01": bad}),
                 "neither cases nor controls": (base, {"AA01": bad})}
        for label, (receipt, wanted) in cases.items():
            with self.subTest(label):
                self.assertEqual(decide([row("AA01")], {("run-a", "h"): receipt}, locks, {})[1], wanted)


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
