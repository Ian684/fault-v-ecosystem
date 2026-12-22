"""Release-check decisions on synthetic ledgers (REL02 findings R2, R6 and M1)."""
import csv
import hashlib
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "packages/fault-lab"))
from release_check import EXTERNAL_BLOCKERS, audit, decide, explain, preflight


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


V2_TARGET = "fv2-pynq-k4_75"
RUNNER_SHA256 = "f4f2d16b969fd740731032d968306434ac8bf49b7063131fd83706ac71d47f64"
LOCKS = {"fv1-asic-core": {"hardware_commit": "pin", "contract_sha256": "contract"},
         V2_TARGET: {"hardware_commit": "pin2", "contract_sha256": "c2"}}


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

    def test_explain_reads_the_row_and_does_not_guess(self):
        rows = [{**row("AA01", "PARTIAL"), "pass_condition": "p1", "limitations": "Old text. Waiting on: hardware: data."},
                {**row("AA02", "PARTIAL"), "pass_condition": "p2", "limitations": "Still open."},
                {**row("AA03"), "pass_condition": "p3", "limitations": "Waiting on: hardware: stale text."}]
        shown = explain(rows, {"AA01": "PARTIAL", "AA02": "PARTIAL", "AA03": "FAILED_RECEIPT",
                               "board": EXTERNAL_BLOCKERS["board"]})
        self.assertEqual(shown["AA01"], {"blocker": "PARTIAL", "requirement": "p1", "waiting_on": "hardware: data."})
        self.assertEqual(shown["AA02"]["waiting_on"], "not stated in the ledger")
        self.assertIn("no longer checks out", shown["AA03"]["waiting_on"])
        self.assertTrue(shown["board"]["waiting_on"].startswith("owner:"))

    def test_every_open_required_row_of_the_real_ledger_says_what_it_waits_for(self):
        with (Path(__file__).resolve().parents[1] / "docs/acceptance/ACCEPTANCE.csv").open(encoding="utf-8",
                                                                                          newline="") as stream:
            rows = [r for r in csv.DictReader(stream) if r["tier"] == "E" and r["status"] != "PASS"]
        for ident, item in explain(rows, {r["id"]: r["status"] for r in rows}).items():
            with self.subTest(row=ident):
                self.assertNotEqual(item["waiting_on"], "not stated in the ledger")

    def test_failed_receipt_in_pass_row_blocks(self):
        failed = {**self.good, "exit": 1}
        status, blockers = decide([row("AA01")], {("run-a", "h"): failed}, LOCKS, {})
        self.assertEqual(blockers, {"AA01": "FAILED_RECEIPT"})

    def test_unverified_receipt_is_missing_raw_evidence(self):
        status, blockers = decide([row("AA01")], {}, LOCKS, {})
        self.assertEqual((status, blockers), ("RELEASE_BLOCKED", {"AA01": "MISSING_RAW_EVIDENCE"}))

    def v2_board(self, **change):
        receipt = {"run_id": "run-a", "exit": 0, "evidence_level": "BOARD_MEASURED", "target": V2_TARGET,
                   **LOCKS[V2_TARGET], "board": {"runner_sha256": RUNNER_SHA256},
                   "cases": {"sdk": {"identity": [0xF2B00100, 4, 0x90083128]}}, "files_sha256": {"sdk.jsonl": "x"}}
        receipt.update(change)
        return receipt

    def test_v2_board_receipt_needs_per_case_raw_jsonl_and_identity(self):
        cases = {"valid": (self.v2_board(), {}),
                 "missing case JSONL": (self.v2_board(files_sha256={"other.jsonl": "x"}), {"AA01": "INVALID_PHYSICAL_PROVENANCE"}),
                 "no identity": (self.v2_board(cases={"sdk": {}}), {"AA01": "INVALID_PHYSICAL_PROVENANCE"}),
                 "identity zero": (self.v2_board(cases={"sdk": {"identity": [0]}}),
                                   {"AA01": "INVALID_PHYSICAL_PROVENANCE"}),
                 "unreviewed runner": (self.v2_board(board={"runner_sha256": "0" * 64}),
                                       {"AA01": "INVALID_PHYSICAL_PROVENANCE"}),
                 "no runner hash": (self.v2_board(board={}), {"AA01": "INVALID_PHYSICAL_PROVENANCE"}),
                 "mock": (self.v2_board(mock=True), {"AA01": "INVALID_PHYSICAL_PROVENANCE"}),
                 "stale contract": (self.v2_board(contract_sha256="old"), {"AA01": "STALE_TARGET_RECEIPT"})}
        for label, (receipt, wanted) in cases.items():
            with self.subTest(label):
                self.assertEqual(decide([row("AA01")], {("run-a", "h"): receipt}, LOCKS, {})[1], wanted)

    def control_decision(self, receipt, logs, follow_up=None, same_row=True):
        with tempfile.TemporaryDirectory() as temp:
            evidence = Path(temp)

            def write(entry, artifacts):
                folder = evidence / entry["run_id"]
                folder.mkdir()
                for name, raw in artifacts.items():
                    (folder / name).write_bytes(raw)
                files = {name: sha(raw) for name, raw in artifacts.items()}
                raw = json.dumps({**entry, "files_sha256": files}).encode()
                (folder / "receipt.json").write_bytes(raw)
                return sha(raw)

            digest = write(receipt, logs)
            ledger = [row("AA01", ids=receipt["run_id"], hashes=digest)]
            if follow_up is not None:
                after_digest = write(follow_up, {"sdk.jsonl": b'{"event":"identity","id":4071620864}\n'})
                if same_row:
                    ledger[0]["evidence_ids"] += " run-b"
                    ledger[0]["artifact_hashes"] += f" {after_digest}"
                else:
                    ledger.append(row("AA02", ids="run-b", hashes=after_digest))
            _, checked = audit(ledger, evidence, sha, json.loads)
            return decide(ledger, checked, LOCKS, {}, evidence=evidence)[1]

    def test_v2_board_controls_require_explicit_kind_provenance_and_follow_up(self):
        base = self.v2_board()
        del base["cases"]
        passing = {"verdict": "PASS", "after": {"verdict": "PASS"}}
        multi = {**base, "kind": "control", "controls": {"deadline": passing}}
        identity = b'{"event":"begin"}\n{"event":"identity","id":4071620864}\n{"event":"end"}\n'
        logs = {"deadline.jsonl": identity}
        bad = {"AA01": "INVALID_PHYSICAL_PROVENANCE"}
        no_commit = {key: value for key, value in multi.items() if key != "hardware_commit"}
        no_contract = {key: value for key, value in multi.items() if key != "contract_sha256"}
        tests = [
            ("cases with identity zero replaced by control null", {**base, "control": None, "verdict": "PASS"},
             {"sdk.jsonl": b'{"event":"identity","id":0}\n'}, bad),
            ("cases renamed to controls", {**base, "controls": {"sdk": {"verdict": "PASS"}}},
             {"sdk.jsonl": identity}, bad),
            ("explicit control lacks after", {**multi, "controls": {"deadline": {"verdict": "PASS"}}}, logs, bad),
            ("failed follow-up", {**multi, "controls": {"deadline": {**passing, "after": {"verdict": "FAIL"}}}},
             logs, bad),
            ("follow-up runner failed",
             {**multi, "controls": {"deadline": {**passing, "after": {"verdict": "PASS", "runner_exit": 1}}}},
             logs, bad),
            ("unrelated JSONL", multi, {"notes.jsonl": identity}, bad),
            ("missing hardware commit", no_commit, logs, {"AA01": "STALE_TARGET_RECEIPT"}),
            ("missing contract hash", no_contract, logs, {"AA01": "STALE_TARGET_RECEIPT"}),
            ("unreviewed runner", {**multi, "board": {"runner_sha256": "0" * 64}}, logs, bad),
            ("identity zero", multi, {"deadline.jsonl": identity.replace(b"4071620864", b"0")}, bad),
            ("malformed JSONL", multi, {"deadline.jsonl": identity + b"invalid"}, bad),
            ("missing identity", multi, {"deadline.jsonl": b'{"event":"begin"}\n{"event":"end"}\n'}, bad),
            ("multiple controls", {**multi, "controls": {"deadline": passing, "reset": {**passing, "file": "raw.jsonl"}}},
             {**logs, "raw.jsonl": identity}, {}),
            ("one log for two controls",
             {**multi, "controls": {"deadline": passing, "reset": {**passing, "file": "deadline.jsonl"}}}, logs, bad),
        ]
        for label, receipt, artifacts, wanted in tests:
            with self.subTest(label):
                self.assertEqual(self.control_decision(receipt, artifacts), wanted)

    def test_v2_single_control_requires_refusal_log_and_passing_cases_in_same_row(self):
        single = self.v2_board(kind="control", control="bitstream", verdict="PASS",
                               refused_before_programming=True, after_run_id="run-b")
        del single["cases"]
        follow_up = self.v2_board(run_id="run-b")
        raw = b'{"event":"begin"}\n{"event":"end","ok":false}\n'
        logs = {"bitstream.jsonl": raw}
        bad = {"AA01": "INVALID_PHYSICAL_PROVENANCE"}
        tests = [
            ("valid refusal and follow-up", single, logs, follow_up, True, {}),
            ("unverified follow-up", single, logs, None, True, bad),
            ("follow-up on another row", single, logs, follow_up, False, bad),
            ("follow-up fails", single, logs, {**follow_up, "exit": 1}, True, bad),
            ("follow-up has a failing case",
             single, logs, self.v2_board(run_id="run-b", cases={"sdk": {"identity": [1], "verdict": "FAIL"}}), True, bad),
            ("follow-up is not a cases receipt", single, logs, {**follow_up, "cases": {}}, True, bad),
            ("refusal has extra event", single, {"bitstream.jsonl": raw + b'{"event":"boot"}\n'},
             follow_up, True, bad),
            ("refusal is not declared", {**single, "refused_before_programming": False}, logs, follow_up, True, bad),
        ]
        for label, receipt, artifacts, after, same_row, wanted in tests:
            with self.subTest(label):
                self.assertEqual(self.control_decision(receipt, artifacts, after, same_row), wanted)

    def test_legacy_control_run_id_alone_does_not_allow_it(self):
        receipt = self.v2_board(run_id="k8-v2-board-bitstream-negative-20261211T011718Z-41cc905b",
                                control="bitstream", verdict="PASS")
        del receipt["cases"]
        self.assertEqual(self.control_decision(receipt, {"runner.jsonl": b'{"event":"begin"}\n{"event":"end"}\n'}),
                         {"AA01": "INVALID_PHYSICAL_PROVENANCE"})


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


class WithoutSpecificationTests(unittest.TestCase):
    def test_result_can_never_be_a_candidate(self):
        # A ledger of one passing row and no other blocker: only the unchecked matrix keeps it from being a candidate.
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            shutil.copytree(Path(__file__).resolve().parents[1] / "contracts", root / "contracts")
            folder = root / "evidence/run-a"
            folder.mkdir(parents=True)
            (folder / "out.txt").write_bytes(b"data")
            receipt = json.dumps({"run_id": "run-a", "exit": 0, "files_sha256": {"out.txt": sha(b"data")}}).encode()
            (folder / "receipt.json").write_bytes(receipt)
            ledger = root / "docs/acceptance/ACCEPTANCE.csv"
            ledger.parent.mkdir(parents=True)
            fields = {**row("AA01", hashes=sha(receipt)), "pass_condition": "p"}
            with ledger.open("w", encoding="utf-8", newline="") as stream:
                writer = csv.DictWriter(stream, fields)
                writer.writeheader()
                writer.writerow(fields)
            report = preflight(root, None, "fv1-asic-core", sha, json.loads, external={}, explained=True)
        self.assertEqual((report["status"], report["blockers"]),
                         ("RELEASE_BLOCKED", {"matrix": "SPECIFICATION_NOT_CHECKED"}))
        self.assertIn("--spec", report["explanation"]["matrix"]["waiting_on"])


if __name__ == "__main__":
    unittest.main()
