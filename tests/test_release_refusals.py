"""Every refusal of release-check, one at a time.

A small repository with every input in place is a release candidate. Each test then breaks one thing and names the
refusal it must cause. `tests/mutate_refusals.py` takes the conditions out of release_check one by one and shows that
these tests notice.
"""
import csv
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "packages/fault-lab"))
from board_attestation import FORMAT, LOCK, format_sha256  # noqa: E402
from release_check import (LEGACY_CONTROL_DIGESTS, REVIEWED_RUNNERS, audit, control_logs_valid,  # noqa: E402
                           ledger_rows, locked_requirements, pass_receipt_issue, preflight, v2_contract_issue,
                           verified_receipt)

V1, V2, H2T = "fv1-test", "fv2-test", "fv2-other"
LOCKS = {name: {"hardware_commit": f"commit of {name}", "contract_sha256": f"contract of {name}"}
         for name in (V1, V2, H2T)}
INVALID = "INVALID_PHYSICAL_PROVENANCE"
SPEC = b"""### 16.1 Required
| ID | Gate | Module | PASS |
|---|---|---|---|
| AA01 | K0 | Core | first |
| AAA02 | K1 | Sim | second |
### 16.2 Optional
| ID | Module | Goal |
|---|---|---|
| O01 | Extra | third |
### 16.3 Closing
| BB01 | K9 | Core | not in the matrix |
"""
IDENTITY = b'{"event":"begin"}\n{"event":"identity","id":7}\n{"event":"end"}\n'


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def dump(value):
    return json.dumps(value).encode()


def write_run(evidence, run, files=None, folder=None, **fields):
    """A run whose receipt lists its files; returns the receipt hash that a ledger row would cite."""
    folder = evidence / (folder or run)
    folder.mkdir(parents=True)
    files = {"out.txt": b"data"} if files is None else files
    for name, raw in files.items():
        (folder / name).write_bytes(raw)
    raw = dump({"run_id": run, "exit": 0, "files_sha256": {name: sha(raw) for name, raw in files.items()}, **fields})
    (folder / "receipt.json").write_bytes(raw)
    return sha(raw)


def row(ident, status, runs, **change):
    tier, gate, module, condition = locked_requirements(SPEC)[ident]
    return {"id": ident, "tier": tier, "gate": gate, "module": module, "requirement": condition,
            "pass_condition": condition, "status": status, "evidence_ids": " ".join(runs),
            "artifact_hashes": " ".join(runs.values()), "command": "command", "reviewer": "reviewer",
            "limitations": "", **change}


def write_ledger(path, rows):
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, rows[0])
        writer.writeheader()
        writer.writerows(rows)


class TemporaryFolder(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()


class RepositoryTests(TemporaryFolder):
    """The whole check, from the specification to the owner's records."""

    def setUp(self):
        super().setUp()
        evidence = self.root / "evidence"
        for name in ("contracts", "docs/acceptance", "evidence"):
            (self.root / name).mkdir(parents=True)
        manifest = dump({"id": V2, "status": "APPROVED", "owner_approval": {"approved": True}, "hardware_commit": "two"})
        self.v2 = {"id": V2, "status": "ACTIVE", "manifest": "v2.json", "hardware_commit": "two",
                   "contract_sha256": sha(manifest)}
        layout = "0123456789abcdef" * 4
        board = {"sdk.jsonl": IDENTITY}
        runs = {"simulated": write_run(evidence, "simulated", target=V1, hardware_commit="one"),
                "no-files": write_run(evidence, "no-files", files={}),
                "measured": write_run(evidence, "measured", files=board, evidence_level="BOARD_MEASURED", target=V2,
                                      hardware_commit="two", contract_sha256=sha(manifest),
                                      board={"runner_sha256": REVIEWED_RUNNERS[0]}, cases={"sdk": {"identity": [7]}})}
        audited = write_run(evidence, "layout-audit", upstream_commit="three-long",
                            archive={"sha256": {"/x/top.gds": layout}})
        approval = write_run(evidence, "approval", evidence_level="OWNER_RECORD", approves_format_sha256=format_sha256())
        answers = write_run(evidence, "answers", files={"device.txt": b"device"}, evidence_level="OWNER_RECORD",
                            format_sha256=format_sha256(), runs={"measured": runs["measured"]},
                            answers=dict.fromkeys(FORMAT["questions"], True), owner_statement="test", channel="test",
                            device_record={**dict.fromkeys(FORMAT["device_fields"], "x"), "raw_file": "device.txt"})
        self.rows = [row("AA01", "PASS", {name: runs[name] for name in ("simulated", "no-files")}),
                     row("AAA02", "PASS", {"measured": runs["measured"]}), row("O01", "REJECTED_OPTIONAL", {})]
        for name, raw in (
                ("spec.md", SPEC), ("decision.md", b"yes"), ("contracts/v2.json", manifest),
                ("contracts/specs.lock.json", dump({"Fault-V_Ecosystem_Codex_Development_Spec.md": sha(SPEC)})),
                ("contracts/target.lock.json", dump({"hardware_commit": "one", "v2_targets": [self.v2],
                                                     "targets": [{"id": V1, "contract_sha256": "v1 contract"}]})),
                ("contracts/h2_identity.lock.json", dump({
                    "decision_record": "decision.md", "audit_run_id": "layout-audit", "audit_receipt_sha256": audited,
                    "hardware_commit": "three", "artifacts_sha256": {"top.gds": layout}})),
                (LOCK, dump({"format_approval": {"run_id": "approval", "sha256": approval},
                             "attestation": {"run_id": "answers", "sha256": answers}}))):
            (self.root / name).write_bytes(raw)

    def report(self, target=V1, spec="spec.md", **options):
        write_ledger(self.root / "docs/acceptance/ACCEPTANCE.csv", self.rows)
        return preflight(self.root, spec and self.root / spec, target, sha, json.loads, **options)

    def blockers(self):
        report = self.report()
        self.assertEqual(report["status"], "RELEASE_BLOCKED" if report["blockers"] else "RELEASE_CANDIDATE")
        return report["blockers"]

    def test_a_complete_repository_is_a_candidate(self):
        report = self.report()
        self.assertEqual((report["status"], report["blockers"], report["rows"]), ("RELEASE_CANDIDATE", {}, 3))
        self.assertNotIn("explanation", report)

    def test_each_missing_input_has_its_own_blocker(self):
        for name, wanted in (("contracts/h2_identity.lock.json", {"h2": "CORE_H2_IDENTITY_REQUIRED"}),
                             (LOCK, {"board": "PHYSICAL_ATTESTATION_REQUIRED"}),
                             ("contracts/v2.json", {"AAA02": "UNKNOWN_TARGET_RECEIPT", "target": "V2_CONTRACT_INVALID"}),
                             ("evidence/simulated/out.txt", {"AA01": "MISSING_RAW_EVIDENCE"})):
            with self.subTest(name):
                raw = (self.root / name).read_bytes()
                (self.root / name).unlink()
                self.assertEqual(self.blockers(), wanted)
                (self.root / name).write_bytes(raw)
                self.assertEqual(self.blockers(), {})

    def test_rows(self):
        self.rows[1]["status"] = "PARTIAL"
        self.assertEqual(self.blockers(), {"AAA02": "PARTIAL"})
        self.rows[1]["status"] = "PASS"
        first, second = self.rows[0]["artifact_hashes"].split()
        failed = write_run(self.root / "evidence", "failed", exit=1)
        for ids, hashes, wanted in (("no-files", second, {"AA01": "MISSING_RAW_EVIDENCE"}),
                                    ("simulated failed", f"{first} {failed}", {"AA01": "FAILED_RECEIPT"})):
            self.rows[0].update(evidence_ids=ids, artifact_hashes=hashes)
            self.assertEqual(self.blockers(), wanted)

    def test_without_the_specification_it_is_never_a_candidate(self):
        report = self.report(spec=None, explained=True)
        self.assertEqual((report["status"], report["blockers"]),
                         ("RELEASE_BLOCKED", {"matrix": "SPECIFICATION_NOT_CHECKED"}))
        self.assertIn("--spec", report["explanation"]["matrix"]["waiting_on"])

    def test_another_specification_or_target_is_refused(self):
        (self.root / "other.md").write_bytes(SPEC.replace(b"first", b"easier"))
        with self.assertRaisesRegex(ValueError, "specification hash mismatch"):
            self.report(spec="other.md")
        for target in ("fv9", V2):
            with self.subTest(target), self.assertRaisesRegex(ValueError, "unknown release target"):
                self.report(target=target)

    def test_the_2_0_contract(self):
        def issue(change=None, manifest=None, lock=None):
            entry = {**self.v2, **(change or {})}
            if manifest is not None:
                entry.update(manifest="changed.json", contract_sha256=sha(dump(manifest)))
                (self.root / "contracts/changed.json").write_bytes(dump(manifest))
            return v2_contract_issue(self.root / "contracts", {"v2_targets": [entry]} if lock is None else lock, sha,
                                     json.loads)
        good = json.loads((self.root / "contracts/v2.json").read_bytes())
        (self.root / "contracts/sub").mkdir()
        for name in (".v2.json", "sub/v2.json"):
            (self.root / "contracts" / name).write_bytes((self.root / "contracts/v2.json").read_bytes())
        self.assertIsNone(issue())
        self.assertIsNone(issue({"status": "APPROVED_STAGED"}))
        self.assertIsNone(issue(manifest=good))
        for lock in ({}, {"v2_targets": []}):
            self.assertEqual(issue(lock=lock), "APPROVED_V2_CONTRACT_REQUIRED")
        self.assertEqual(issue({"status": "PROPOSED"}), "APPROVED_V2_CONTRACT_REQUIRED")
        for change in ({"manifest": "sub/v2.json"}, {"manifest": "sub\\v2.json"}, {"manifest": ".v2.json"},
                       {"manifest": "absent.json"}, {"contract_sha256": "0" * 64}):
            with self.subTest(change):
                self.assertEqual(issue(change), "V2_CONTRACT_INVALID")
        for change in ({"id": "other"}, {"status": "DRAFT"}, {"owner_approval": {"approved": "yes"}},
                       {"owner_approval": {}}, {"hardware_commit": "other"}):
            with self.subTest(change):
                self.assertEqual(issue(manifest={**good, **change}), "V2_CONTRACT_INVALID")


class MatrixTests(TemporaryFolder):
    def test_the_specification_table_is_read(self):
        self.assertEqual(locked_requirements(SPEC), {
            "AA01": ("E", "K0", "Core", "first"), "AAA02": ("E", "K1", "Sim", "second"),
            "O01": ("O", "OPTIONAL", "Extra", "third")})

    def test_the_ledger_must_be_the_same_matrix(self):
        rows = [row(ident, "NOT_RUN", {}) for ident in locked_requirements(SPEC)]

        def read(changed):
            write_ledger(self.root / "ledger.csv", changed)
            return ledger_rows(self.root / "ledger.csv", locked_requirements(SPEC))
        self.assertEqual(read(rows), rows)
        for change in (rows[1:], [*rows, rows[0]], [{**rows[0], "status": "PASS"}, *rows],
                       *([{**rows[0], name: "x"}, *rows[1:]] for name in ("id", "tier", "gate", "module",
                                                                          "pass_condition"))):
            with self.assertRaisesRegex(ValueError, "differs from the locked specification"):
                read(change)
        with self.assertRaisesRegex(ValueError, "requirement text differs"):
            read([{**rows[0], "requirement": "easier"}, *rows[1:]])


class EvidenceFileTests(TemporaryFolder):
    def check(self, run, digest):
        return verified_receipt(self.root / "evidence", run, digest, sha, json.loads)

    def refused(self, message, run, digest):
        with self.assertRaisesRegex(ValueError, message):
            self.check(run, digest)

    def write(self, run, **fields):
        return write_run(self.root / "evidence", run, **fields)

    def test_the_receipt_is_the_cited_one(self):
        self.assertEqual(self.check("run-a", self.write("run-a"))["run_id"], "run-a")
        self.refused("receipt hash mismatch", "run-a", "0" * 64)
        self.refused("invalid evidence ID", "run_b", self.write("run_b"))
        self.refused("incorrect run ID", "run-c", self.write("run-a", folder="run-c"))

    def test_every_listed_file_is_checked_and_belongs_to_the_run(self):
        (self.root / "evidence").mkdir()
        (self.root / "evidence/outside.txt").write_bytes(b"outside")
        for number, key in enumerate(("files_sha256", "logs_sha256")):
            for name, digest in (("out.txt", "0" * 64), ("../outside.txt", sha(b"outside"))):
                run = f"run-{number}-{len(name)}"
                with self.subTest(key=key, name=name):
                    self.refused("artifact mismatch", run, self.write(run, **{key: {name: digest}}))

    def test_links_do_not_count_as_evidence(self):
        real, evidence = self.root / "elsewhere", self.root / "evidence"
        digest = write_run(real, "whole-run")
        file_only = self.write("linked-file")
        in_folder = self.write("linked-folder", files={}, files_sha256={"sub/out.txt": sha(b"data")})
        (evidence / "linked-receipt").mkdir()
        (evidence / "linked-file/out.txt").unlink()
        try:
            os.symlink(real / "whole-run", evidence / "whole-run", target_is_directory=True)
            os.symlink(real / "whole-run/receipt.json", evidence / "linked-receipt/receipt.json")
            os.symlink(real / "whole-run/out.txt", evidence / "linked-file/out.txt")
            os.symlink(real / "whole-run", evidence / "linked-folder/sub", target_is_directory=True)
        except OSError as error:
            self.skipTest(f"links are not allowed here: {error}")
        self.refused("escapes the registry", "whole-run", digest)
        self.refused("escapes its run", "linked-receipt", digest)
        self.refused("artifact mismatch", "linked-file", file_only)
        self.refused("artifact mismatch", "linked-folder", in_folder)


class LedgerRowTests(TemporaryFolder):
    def audit(self, *rows, digest=sha):
        return audit(rows, self.root, digest, json.loads)

    def test_status_words(self):
        for ident, status in (("AA01", "DONE"), ("AA01", "REJECTED_OPTIONAL"), ("O01", "DONE")):
            with self.subTest(status), self.assertRaisesRegex(ValueError, f"invalid status for {ident}"):
                self.audit(row(ident, status, {}))
        result, checked = self.audit(row("O01", "REJECTED_OPTIONAL", {}),
                                     *(row("AA01", status, {}) for status in ("NOT_RUN", "BLOCKED", "STALE", "FAIL")))
        self.assertEqual((checked, result["status_counts"]["O"]), ({}, {"REJECTED_OPTIONAL": 1}))

    def test_a_claimed_row_needs_complete_evidence(self):
        good = write_run(self.root, "run-a")
        for status in ("PASS", "PARTIAL"):
            self.assertEqual(self.audit(row("AA01", status, {"run-a": good}))[0]["evidence_receipts_verified"], 1)
            with self.subTest(status), self.assertRaisesRegex(ValueError, "receipt hash mismatch"):
                self.audit(row("AA01", status, {"run-a": "0" * 64}))
            for change in ({"evidence_ids": "", "artifact_hashes": ""}, {"evidence_ids": "run-a run-b"},
                           {"evidence_ids": "run-a run-a", "artifact_hashes": f"{good} {good}"},
                           {"command": " "}, {"reviewer": " "}):
                with self.subTest(status, **change), self.assertRaisesRegex(ValueError, "insufficient evidence for AA01"):
                    self.audit(row("AA01", status, {"run-a": good}, **change))

    def test_a_receipt_that_two_rows_cite_is_read_once(self):
        good, read = write_run(self.root, "run-a"), []
        self.audit(row("AA01", "PASS", {"run-a": good}), row("AAA02", "PASS", {"run-a": good}),
                   digest=lambda raw: read.append(raw) or sha(raw))
        self.assertEqual(len(read), 2)      # the receipt and its one file


class ReceiptTests(unittest.TestCase):
    def check(self, base, *cases, **context):
        for change, wanted in cases:
            with self.subTest(change):
                self.assertEqual(pass_receipt_issue({**base, **change}, LOCKS, **context), wanted)

    def test_result(self):
        files = {"run_id": "run-a", "files_sha256": {"out.txt": "x"}}
        self.check({**files, "exit": 0},
                   ({}, None), ({"files_sha256": {}, "logs_sha256": {"log": "x"}}, None), ({"pass": True}, None),
                   ({"files_sha256": {}}, "MISSING_RAW_EVIDENCE"),
                   *(({"status": word}, "UNSUCCESSFUL_RECEIPT")
                     for word in ("FAIL", "FAILED", "STALE", "BLOCKED", "NOT_RUN", "PARTIAL")),
                   *(({"exit": code}, "FAILED_RECEIPT") for code in (1, True, False, "0", 0.0, None)),
                   *(({"pass": value}, "FAILED_RECEIPT") for value in (False, 1, "yes", None)),
                   ({"exit": 1, "pass": True}, "FAILED_RECEIPT"),
                   ({"exit": 1, "results": [{"exit": 0}]}, "FAILED_RECEIPT"))
        # No exit code for the run itself: the first runs recorded one for each tool or target.
        self.check(files, ({"pass": True}, None), ({"results": [{"exit": 0}]}, None),
                   ({"results": {"a": {"exit": 0}, "b": {"exit": 0}}}, None), ({"tools": {"a": {"exit": 0}}}, None),
                   *((change, "FAILED_RECEIPT") for change in (
                       {"results": [{"exit": 0}, {"exit": 1}]}, {"tools": {"a": {"exit": 1}}},
                       {"results": [{"comparisons": 5}]}, {"results": ["fine"]}, {"results": [{"exit": False}]})),
                   *((change, "NO_RECORDED_RESULT") for change in ({}, {"results": []}, {"results": "fine"})))

    def test_target(self):
        self.check({"exit": 0, "files_sha256": {"out.txt": "x"}, "target": V1},
                   ({}, None), (LOCKS[V1], None), ({"target": V2, "evidence_level": "SIM"}, None),
                   ({"hardware_commit": "older"}, "STALE_TARGET_RECEIPT"),
                   ({"contract_sha256": "other"}, "STALE_TARGET_RECEIPT"),
                   ({"target": "fv9"}, "UNKNOWN_TARGET_RECEIPT"), ({"target": [V1]}, "UNKNOWN_TARGET_RECEIPT"))

    def test_1_0_board_run(self):
        for level in ("BOARD_MEASURED", "BOARD"):
            self.check({"exit": 0, "evidence_level": level, "board": {"id": 7}, "files_sha256": {"physical.jsonl": "x"}},
                       ({}, None), ({"target": V1}, None),
                       *((change, INVALID) for change in (
                           {"board": "PYNQ"}, {"board": {}}, {"board": {"id": 0}}, {"board": {"id": True}},
                           {"board": {"id": "7"}}, {"files_sha256": {"other.jsonl": "x"}}, {"mock": True},
                           {"execution_scope": "RTL_ONLY"}, {"execution_scope": "LOCAL_PREPARE"},
                           {"execution_scope": "SIM"})))

    def board(self, **change):
        return {"run_id": "run-a", "exit": 0, "evidence_level": "BOARD_MEASURED", "target": V2, **LOCKS[V2],
                "board": {"runner_sha256": REVIEWED_RUNNERS[-1]}, "files_sha256": {"sdk.jsonl": "x"},
                "cases": {"sdk": {"identity": [7]}}, **change}

    def test_2_0_board_run(self):
        for level in ("BOARD_MEASURED", "BOARD"):
            self.check(self.board(evidence_level=level), ({}, None),
                       ({"hardware_commit": "older"}, "STALE_TARGET_RECEIPT"),
                       *((change, INVALID) for change in (
                           {"board": "PYNQ"}, {"board": {"runner_sha256": "0" * 64}}, {"mock": True},
                           {"files_sha256": ["sdk.jsonl"]}, {"files_sha256": {"other.jsonl": "x"}},
                           {"cases": None}, {"cases": ["sdk"]}, {"cases": {}}, {"cases": {"sdk": "PASS"}},
                           *({"cases": {"sdk": {"identity": value}}} for value in (None, 7, [], [0], [True], ["7"])))))

    def test_the_two_older_control_receipts_are_accepted_by_their_exact_bytes_only(self):
        lock = json.loads((ROOT / "contracts/target.lock.json").read_bytes())
        for run, digest in LEGACY_CONTROL_DIGESTS.items():
            raw = (ROOT / "evidence" / run / "receipt.json").read_bytes()
            self.assertEqual(sha(raw), digest)
            for given, wanted in ((digest, None), ("0" * 64, INVALID), (None, INVALID)):
                with self.subTest(run=run, given=given):
                    issue = pass_receipt_issue(json.loads(raw), {item["id"]: item for item in lock["v2_targets"]},
                                               digest=given)
                    self.assertEqual(issue, wanted)


class ControlTests(TemporaryFolder):
    """A board run whose purpose is a refusal or a fault."""

    def setUp(self):
        super().setUp()
        self.folder = self.root / "run"
        self.folder.mkdir()
        for path in (self.folder / "deadline.jsonl", self.folder / "notes.txt", self.folder / "unlisted.jsonl",
                     self.root / "outside.jsonl"):
            path.write_bytes(IDENTITY)
        self.files = dict.fromkeys(("deadline.jsonl", "notes.txt", "../outside.jsonl", "absent.jsonl"), sha(IDENTITY))

    def test_log(self):
        self.assertTrue(control_logs_valid({"deadline": {}}, self.files, self.folder))
        self.assertTrue(control_logs_valid({"x": {"file": "deadline.jsonl"}}, self.files, self.folder))
        for controls in (None, ["deadline"], {}, {" ": {"file": "deadline.jsonl"}}, {"deadline": "PASS"},
                         {"deadline": {"refused_before_programming": True}},
                         *({"x": {"file": name}} for name in (5, "notes.txt", "unlisted.jsonl", "../outside.jsonl",
                                                              "absent.jsonl"))):
            with self.subTest(controls=controls):
                self.assertFalse(control_logs_valid(controls, self.files, self.folder))
        self.assertFalse(control_logs_valid({"deadline": {}}, self.files, None))
        self.assertFalse(control_logs_valid({"deadline": {}}, {"deadline.jsonl": "0" * 64}, self.folder))
        for raw in (IDENTITY + b"5\n", IDENTITY + b"broken", IDENTITY.replace(b"identity", b"boot"),
                    *(IDENTITY.replace(b"7", value) for value in (b"0", b"true", b'"7"'))):
            with self.subTest(raw=raw):
                (self.folder / "deadline.jsonl").write_bytes(raw)
                self.assertFalse(control_logs_valid({"deadline": {}}, {"deadline.jsonl": sha(raw)}, self.folder))

    def test_receipt(self):
        def issue(receipt, after=None):
            rows = None if after is None else {"run-b": after}
            return pass_receipt_issue(receipt, LOCKS, folder=self.folder, row_receipts=rows)
        after = ReceiptTests.board(self, run_id="run-b")
        control = {key: value for key, value in after.items() if key != "cases"}
        control.update(run_id="run-a", kind="control", files_sha256=self.files)
        passing = {"verdict": "PASS", "after": {"verdict": "PASS"}}
        several = {**control, "controls": {"deadline": passing}}
        self.assertIsNone(issue(several))
        for change in ({"cases": after["cases"]}, {"controls": {"deadline": {**passing, "verdict": "FAIL"}}},
                       *({"controls": {"deadline": {**passing, "after": value}}} for value in (
                           None, {"verdict": "FAIL"}, {"verdict": "PASS", "runner_exit": 1}))):
            with self.subTest(change):
                self.assertEqual(issue({**several, **change}), INVALID)
        single = {**control, "control": "deadline", "verdict": "PASS", "after_run_id": "run-b"}
        self.assertIsNone(issue(single, after))
        self.assertEqual(issue(single), INVALID)
        for change in ({"control": 5}, {"verdict": "FAIL"}, {"after_run_id": ["run-b"]}, {"after_run_id": "run-c"}):
            with self.subTest(change):
                self.assertEqual(issue({**single, **change}, after), INVALID)
        for change in ({"target": H2T, **LOCKS[H2T]}, {"evidence_level": "SIM"}, {"verdict": "FAIL"}, {"exit": 1},
                       {"kind": "control"}, several,
                       {"cases": {"sdk": {"identity": [7], "verdict": "FAIL"}}}, {"cases": {}}):
            with self.subTest(after=change):
                self.assertEqual(issue(single, {**after, **change}), INVALID)


if __name__ == "__main__":
    unittest.main()
