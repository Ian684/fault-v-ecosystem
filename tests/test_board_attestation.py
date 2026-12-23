"""release-check's board witness gate (ADR 0047): only a complete, owner-approved, unmodified record clears it."""
import csv
from hashlib import sha256
import json
from pathlib import Path
import re
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "packages/fault-lab"))
from board_attestation import FORMAT, LOCK, MEASURED, attestation_issue, format_sha256, physical_runs  # noqa: E402
from release_check import verified_receipt  # noqa: E402

sys.path.insert(0, str(ROOT / "tests"))
from make_board_attestation import FORMAT_APPROVAL, board_runs  # noqa: E402


def sha(raw):
    return sha256(raw).hexdigest()


CITED = {("run-a", "a" * 64): {"evidence_level": "BOARD_MEASURED"},
         ("run-b", "b" * 64): {"evidence_level": "BOARD_RECORD_REVIEW", "board": "PYNQ-Z2"},
         ("run-c", "c" * 64): {"evidence_level": "BOARD_RECORD_REVIEW"},
         ("run-d", "d" * 64): {"evidence_level": "RTL"},
         # A release profile names the board run that it started; that run is cited by itself.
         ("run-p", "f" * 64): {"evidence_level": "RTL", "board": {"run_id": "run-a"},
                               "receipts": {"run-x": {"receipt_sha256": "x"}}}}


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
                       {"owner_statement": 5}, {"channel": None}, {"device_record": "x"},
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

    def test_a_run_behind_a_cited_re_audit_counts(self):
        raw = json.dumps({"run_id": "run-r", "exit": 1, "evidence_level": "BOARD_MEASURED"}).encode()
        folder = self.root / "evidence/run-r"
        folder.mkdir(parents=True)
        (folder / "receipt.json").write_bytes(raw)
        review = {"evidence_level": "BOARD_RECORD_REVIEW", "receipts": {"run-r": {"receipt_sha256": sha(raw)}}}
        cited = {**CITED, ("review", "e" * 64): review}
        self.assertEqual(self.issue(cited), "PHYSICAL_ATTESTATION_OUTDATED")
        self.record["runs"]["run-r"] = sha(raw)
        self.assertIsNone(self.issue(cited))
        (folder / "receipt.json").write_bytes(raw + b" ")
        self.assertEqual(self.check(cited), "PHYSICAL_ATTESTATION_INVALID")
        with self.assertRaisesRegex(ValueError, "another version of run-r"):
            physical_runs({**cited, ("run-r", "f" * 64): {"evidence_level": "BOARD_MEASURED"}})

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


class LedgerTests(unittest.TestCase):
    """The real ledger and the owner's real approval."""

    @classmethod
    def setUpClass(cls):
        with (ROOT / "docs/acceptance/ACCEPTANCE.csv").open(encoding="utf-8", newline="") as stream:
            cls.rows = list(csv.DictReader(stream))
        cls.receipts = {(run, digest): cls.load(run) for row in cls.rows if row["status"] in {"PASS", "PARTIAL"}
                        for run, digest in zip(row["evidence_ids"].split(), row["artifact_hashes"].split())}

    @staticmethod
    def load(run):
        return json.loads((ROOT / "evidence" / run / "receipt.json").read_bytes())

    def test_the_owner_approved_the_present_format(self):
        raw = (ROOT / "evidence" / FORMAT_APPROVAL / "receipt.json").read_bytes()
        approval = verified_receipt(ROOT / "evidence", FORMAT_APPROVAL, sha(raw), sha, json.loads)
        self.assertEqual(approval["approves_format_sha256"], format_sha256())

    def test_no_board_run_behind_the_ledger_or_the_claims_is_missing(self):
        """A receipt can rely on a board run by name only, as the 2.0 re-audits do with the run of 2026-12-13."""
        def same(run):   # a later audit of the same raw record is the same board run
            return self.load(run).get("files_sha256", {}).get("physical.jsonl") or run

        listed = {same(run) for run in physical_runs(self.receipts)}
        # The owner's own records also name runs of earlier firmware pins. They record decisions and support no result.
        cited = [receipt for (run, _), receipt in self.receipts.items() if not run.startswith("owner-")]
        text = json.dumps(cited) + (ROOT / "docs/research/CLAIMS.csv").read_text(encoding="utf-8")
        for run in sorted(set(re.findall(r"\bk\d-[A-Za-z0-9-]+", text))):
            if (ROOT / "evidence" / run / "receipt.json").is_file() and self.load(run).get("evidence_level") in MEASURED:
                self.assertIn(same(run), listed, f"{run} is relied on, but the owner's list does not show it")

    def test_the_form_shows_every_listed_receipt_once(self):
        shown = board_runs(ROOT, self.rows, self.receipts)
        self.assertEqual(sorted(run for entry in shown for run in entry["receipts"]), list(physical_runs(self.receipts)))
        for entry in shown:
            day, what, consent = entry["text"]
            self.assertRegex(day, r"^2026-\d\d-\d\d")
            self.assertTrue(what and consent and entry["rows"], entry)


if __name__ == "__main__":
    unittest.main()
