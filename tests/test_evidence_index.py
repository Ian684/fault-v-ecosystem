"""The claim index (LAB09): a claim needs a passing run of the level that it names, and complete text."""
import csv
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "packages/fault-lab"))
from evidence_index import FIELDS, verify_claims  # noqa: E402
from run_schema import census, classify  # noqa: E402

TARGET = {"id": "fv2-test", "status": "ACTIVE", "hardware_commit": "two", "contract_sha256": "c"}


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


class Runs(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def write(self, run, receipt=None, files=None, **fields):
        folder = self.root / "evidence" / run
        folder.mkdir(parents=True, exist_ok=True)
        files = {"out.txt": b"data"} if files is None else files
        for name, raw in files.items():
            (folder / name).write_bytes(raw)
        if receipt is None:
            receipt = {"run_id": run, "exit": 0, "evidence_level": "SIM",
                       "files_sha256": {name: sha(raw) for name, raw in files.items()}, **fields}
        raw = json.dumps(receipt).encode()
        (folder / "receipt.json").write_bytes(raw)
        return sha(raw)


class ClaimTests(Runs):
    def setUp(self):
        super().setUp()
        (self.root / "contracts").mkdir()
        (self.root / "contracts/target.lock.json").write_text(json.dumps({"v2_targets": [TARGET]}))

    def claim(self, run, digest, **change):
        return {"claim_id": "CLAIM-1", "evidence_level": "SIM", "scope": "s", "statement": "t", "run_id": run,
                "receipt_sha256": digest, "limitation": "l", **change}

    def verify(self, *rows, fields=FIELDS):
        with (self.root / "claims.csv").open("w", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, fields)
            writer.writeheader()
            writer.writerows(rows)
        return verify_claims(self.root, self.root / "claims.csv", sha, json.loads)["claims"]

    def refused(self, message, *rows, **options):
        with self.assertRaisesRegex(ValueError, message):
            self.verify(*rows, **options)

    def test_text_and_index(self):
        good = self.claim("run-a", self.write("run-a"))
        self.assertEqual(self.verify(good), {"CLAIM-1": {name: good[name] for name in FIELDS if name != "claim_id"}})
        self.assertEqual(len(self.verify(good, {**good, "claim_id": "CLAIM-2"})), 2)
        self.refused("claim index is empty")
        self.refused("unexpected claim index fields", {**good, "extra": "x"}, fields=[*FIELDS, "extra"])
        self.refused("invalid or repeated claim", good, good)
        for change in ({"claim_id": ""}, {"claim_id": "claim-1"}, {"evidence_level": "OWNER_RECORD"}, {"scope": " "},
                       {"statement": ""}, {"limitation": " "}):
            with self.subTest(change):
                self.refused("invalid or repeated claim", {**good, **change})
        text = (self.root / "claims.csv").read_text(encoding="utf-8").splitlines()[0]
        (self.root / "claims.csv").write_text(text + "\nCLAIM-1,SIM,s\n", encoding="utf-8")     # the row ends early
        with self.assertRaisesRegex(ValueError, "invalid or repeated claim"):
            verify_claims(self.root, self.root / "claims.csv", sha, json.loads)

    def test_the_run_behind_it(self):
        good = self.claim("run-a", self.write("run-a"))
        self.refused("lowercase SHA-256", {**good, "receipt_sha256": good["receipt_sha256"].upper()})
        self.refused("receipt hash mismatch", {**good, "receipt_sha256": "0" * 64})
        self.refused("failed or incompatible", {**good, "evidence_level": "BOARD_MEASURED"})
        for change in ({"exit": 1}, {"exit": True}, {"exit": False}, {"exit": None}):
            with self.subTest(change):
                self.refused("failed or incompatible", self.claim("run-b", self.write("run-b", **change)))
        with patch("run_schema.classify", return_value={"claim_citable": False}):
            self.refused("does not conform", good)

    def test_a_sweep_is_cited_by_the_level_that_its_candidates_share(self):
        def sweep(level="SIM", second="SIM", **child):
            digest = self.write("child", **{"variant": "v", **child})
            candidates = [{"id": "v", "evidence_level": level, "receipt": {"id": "child", "sha256": digest}},
                          {"id": "v", "evidence_level": second, "receipt": {"id": "child", "sha256": digest}}]
            files = {"out.txt": sha(b"data")}
            return self.claim("sweep", self.write("sweep", {"run_id": "sweep", "exit": 0, "files_sha256": files,
                                                            "candidates": candidates}))
        self.assertEqual(len(self.verify(sweep())), 1)
        self.refused("failed or incompatible", sweep(second="SYNTH"))
        for child in ({"exit": 1}, {"variant": "other"}, {"evidence_level": "SYNTH"}):
            with self.subTest(child):
                self.refused("invalid child receipt", sweep(**child))

    def test_a_review_of_an_archived_board_run_must_match_its_audit(self):
        def review(windows=5, **change):
            audit = {"run_id": "review", "exit": 0, "evidence_level": "BOARD_RECORD_REVIEW", "replays": 2,
                     "normal": {"distinct_windows": 3}, "sustained": {"windows": windows}}
            files = {"audit.json": json.dumps({**audit, **change}).encode()}
            return self.claim("review", self.write("review", files=files, **audit), evidence_level="BOARD_RECORD_REVIEW")
        self.assertEqual(len(self.verify(review())), 1)
        for change in ({"windows": 6}, {"replays": 1}):
            with self.subTest(change):
                self.refused("archived board counts or audit identity differ", review(**change))

    def test_a_2_0_run_must_be_linked_to_the_locked_target(self):
        link = {"target": TARGET["id"], "hardware_commit": "two", "contract_sha256": "c"}
        shown = self.verify(self.claim("run-a", self.write("run-a", **link)))
        self.assertEqual(shown["CLAIM-1"]["v2_target_status"], "ACTIVE")
        self.refused("not linked to the locked target: fv2-test: CLAIM-1",
                     self.claim("run-b", self.write("run-b", **{**link, "hardware_commit": "other"})))


class RunSchemaTests(Runs):
    def test_every_kind_of_run_is_classified(self):
        files = {"out.txt": sha(b"data")}
        good = {"exit": 0, "evidence_level": "SIM", "files_sha256": files}
        cases = {
            "conforming": (good, "CONFORMING", []),
            "failed": ({**good, "exit": 1}, "CONFORMING", []),
            "owner": ({**good, "evidence_level": "OWNER_RECORD"}, "CONFORMING_RUN_ONLY", []),
            "logs": ({**good, "logs_sha256": files}, "CONFORMING", []),
            "other-id": ({**good, "run_id": "x"}, "LEGACY", ["run_id differs from the folder"]),
            "no-exit": ({**good, "exit": True}, "LEGACY", ["exit is not an integer"]),
            "no-level": ({"exit": 0, "files_sha256": files}, "LEGACY", ["no evidence_level"]),
            "new-level": ({**good, "evidence_level": "GUESS"}, "LEGACY", ["unknown evidence_level GUESS"]),
            "changed": ({**good, "files_sha256": {"out.txt": "0" * 64}}, "BROKEN", ["out.txt: hash differs"]),
            "changed-log": ({**good, "logs_sha256": {"out.txt": "0" * 64}}, "BROKEN", ["out.txt: hash differs"]),
            "absent": ({**good, "files_sha256": {"no.txt": "x"}}, "BROKEN", ["no.txt: missing"]),
            "outside": ({**good, "files_sha256": {"../x.txt": "x"}}, "BROKEN", ["../x.txt: escapes the run"]),
            "no-map": ({**good, "files_sha256": ["out.txt"]}, "BROKEN", ["files_sha256 is not a map"]),
            "list": ([], "INVALID", ["receipt is not an object"]),
        }
        for run, (receipt, schema, problems) in cases.items():
            self.write(run, {"run_id": run, **receipt} if isinstance(receipt, dict) else receipt)
            with self.subTest(run):
                record = classify(self.root / "evidence" / run)
                self.assertEqual((record["schema"], record["problems"]), (schema, problems))
                self.assertEqual(record.get("claim_citable", False), run in ("conforming", "logs"))
        (self.root / "evidence/conforming/receipt.json").rename(self.root / "evidence/failed/other.json")
        (self.root / "evidence/list/receipt.json").write_bytes(b"{")
        self.assertEqual(classify(self.root / "evidence/conforming")["schema"], "NO_RECEIPT")
        self.assertEqual(classify(self.root / "evidence/list")["problems"], ["receipt is not JSON"])
        (self.root / "evidence/note.txt").write_bytes(b"not a run")
        rows, totals = census(self.root / "evidence", skip={"owner"})
        self.assertEqual((len(rows), totals), (len(cases) - 1, {
            "runs": 13, "failed_runs_kept": 1, "claim_citable": 1,
            "by_schema": {"NO_RECEIPT": 1, "CONFORMING": 2, "LEGACY": 4, "BROKEN": 5, "INVALID": 1}}))


if __name__ == "__main__":
    unittest.main()
