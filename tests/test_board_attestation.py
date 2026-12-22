"""release-check's board witness gate (ADR 0047): only a complete, owner-approved, unmodified record clears it."""
from hashlib import sha256
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "packages/fault-lab"))
from board_attestation import FORMAT, LOCK, attestation_issue, format_sha256, physical_runs  # noqa: E402
from release_check import verified_receipt  # noqa: E402


def sha(raw):
    return sha256(raw).hexdigest()


CITED = {("run-a", "a" * 64): {"evidence_level": "BOARD_MEASURED"},
         ("run-b", "b" * 64): {"evidence_level": "BOARD_RECORD_REVIEW", "board": "PYNQ-Z2"},
         ("run-c", "c" * 64): {"evidence_level": "BOARD_RECORD_REVIEW"},
         ("run-d", "d" * 64): {"evidence_level": "RTL"}}


class BoardAttestationTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        (self.root / "contracts").mkdir()
        self.approval = {"run_id": "approval", "exit": 0, "evidence_level": "OWNER_RECORD",
                         "approves_format_sha256": format_sha256()}
        self.record = {"run_id": "answers", "exit": 0, "evidence_level": "OWNER_RECORD",
                       "format_sha256": format_sha256(), "runs": {"run-a": "a" * 64, "run-b": "b" * 64},
                       "answers": {name: True for name in FORMAT["questions"]},
                       "owner_statement": "test words", "channel": "test",
                       "device_record": {**{name: "x" for name in FORMAT["device_fields"]}, "raw_file": "device.txt"},
                       "files_sha256": {"device.txt": sha(b"device")}}

    def issue(self, cited=CITED):
        lock = {}
        for part, receipt in (("format_approval", self.approval), ("attestation", self.record)):
            folder = self.root / "evidence" / receipt["run_id"]
            folder.mkdir(parents=True, exist_ok=True)
            if part == "attestation":
                (folder / "device.txt").write_bytes(b"device")
            raw = json.dumps(receipt).encode()
            (folder / "receipt.json").write_bytes(raw)
            lock[part] = {"run_id": receipt["run_id"], "sha256": sha(raw)}
        (self.root / LOCK).write_text(json.dumps(lock))
        return self.check(cited)

    def check(self, cited=CITED):
        return attestation_issue(self.root, cited, sha, json.loads, verified_receipt)

    def test_only_runs_that_touched_a_board_are_listed(self):
        self.assertEqual(physical_runs(CITED), {"run-a": "a" * 64, "run-b": "b" * 64})

    def test_no_record_blocks_and_a_complete_one_clears(self):
        self.assertEqual(self.check(), "PHYSICAL_ATTESTATION_REQUIRED")
        self.assertIsNone(self.issue())

    def test_each_answer_must_be_a_real_yes(self):
        for name in FORMAT["questions"]:
            for value in (None, False, 1, "yes"):
                with self.subTest(name=name, value=value):
                    self.record["answers"] = {**{n: True for n in FORMAT["questions"]}, name: value}
                    self.assertEqual(self.issue(), "PHYSICAL_ATTESTATION_INVALID")
        self.record["answers"] = {}
        self.assertEqual(self.issue(), "PHYSICAL_ATTESTATION_INVALID")

    def test_incomplete_or_foreign_records_are_refused(self):
        good = self.record
        for change in ({"owner_statement": "  "}, {"channel": ""}, {"evidence_level": "HOST"}, {"exit": 1},
                       {"format_sha256": "0" * 64}, {"device_record": {}}, {"runs": None},
                       {"device_record": {**good["device_record"], "sd_cid": ""}},
                       {"device_record": {**good["device_record"], "raw_file": "other.txt"}}):
            with self.subTest(change=change):
                self.record = {**good, **change}
                self.assertEqual(self.issue(), "PHYSICAL_ATTESTATION_INVALID")

    def test_the_owner_must_have_approved_this_format(self):
        good = self.approval
        for change in ({"approves_format_sha256": "0" * 64}, {"evidence_level": "HOST"}, {"exit": 1}):
            with self.subTest(change=change):
                self.approval = {**good, **change}
                self.assertEqual(self.issue(), "PHYSICAL_ATTESTATION_INVALID")

    def test_a_new_or_changed_run_makes_it_outdated(self):
        new = {**CITED, ("run-e", "e" * 64): {"evidence_level": "BOARD_MEASURED"}}
        self.assertEqual(self.issue(new), "PHYSICAL_ATTESTATION_OUTDATED")
        changed = {key: value for key, value in CITED.items() if key[0] != "run-a"}
        changed["run-a", "9" * 64] = {"evidence_level": "BOARD_MEASURED"}
        self.assertEqual(self.issue(changed), "PHYSICAL_ATTESTATION_OUTDATED")

    def test_changed_or_missing_files_are_refused(self):
        for name in ("evidence/answers/device.txt", "evidence/answers/receipt.json", "evidence/approval/receipt.json"):
            for tamper in (lambda path: path.write_bytes(path.read_bytes() + b" "), Path.unlink):
                with self.subTest(name=name):
                    self.assertIsNone(self.issue())
                    tamper(self.root / name)
                    self.assertEqual(self.check(), "PHYSICAL_ATTESTATION_INVALID")
        self.assertIsNone(self.issue())
        (self.root / LOCK).write_text("{}")
        self.assertEqual(self.check(), "PHYSICAL_ATTESTATION_INVALID")


if __name__ == "__main__":
    unittest.main()
