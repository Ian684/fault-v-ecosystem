"""Offline REL01 controls. No SSH, SCP, hardware checkout or RTL tools."""
from contextlib import ExitStack, redirect_stdout
from hashlib import sha256
import io
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import run_release_profile as profile
import run_v2_board as board
import run_v2_board_reaudit as review


class ReleaseProfileTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.checkout = self.root / "clean"
        self.evidence = self.checkout / "evidence"
        self.evidence.mkdir(parents=True)
        (self.root / "evidence").mkdir()
        (self.root / ".tooling").mkdir()
        (self.checkout / "contracts").mkdir()
        shutil.copy(board.ROOT / "contracts/target.lock.json", self.checkout / "contracts")
        stack = ExitStack()
        self.addCleanup(stack.close)
        stack.enter_context(patch.object(profile, "ROOT", self.root))
        stack.enter_context(patch.object(board, "ROOT", self.checkout))
        stack.enter_context(patch.object(review, "ROOT", self.checkout))
        stack.enter_context(redirect_stdout(io.StringIO()))
        self.remote = stack.enter_context(patch.object(board, "remote"))
        self.process = stack.enter_context(patch.object(subprocess, "run"))
        self.run_id = "k7-v2-board-20261217T000000Z-1234abcd"

    def test_default_stops_after_archived_audits(self):
        self.check_profile(False)

    def test_explicit_board_after_adr_0032(self):
        self.check_profile(True)

    def check_profile(self, enabled):
        def put(folder, **data):
            folder.mkdir(parents=True)
            (folder / "receipt.json").write_text(json.dumps(data))

        scenario = self.root / "evidence/scenario"
        put(scenario, exit=0, host_test_counts={}, runs=[], matching={"package_sha256": "test"})
        (scenario / "linux-host.stderr").touch()
        put(self.evidence / profile.AUDIT, models={})
        put(self.evidence / "negative", exit=0)
        for old in profile.PHYSICAL:
            put(self.evidence / old, run_id=old)
        put(self.evidence / "physical", run_id="physical")
        blockers = {"board": "required"}
        if not enabled:
            blockers["h2"] = "required"
        outputs = ["head", "head", "", {"run_id": "scenario"}, {"package_sha256": profile.OS_PACKAGE},
                   {"halt": [9], "output": {"uart_data": 73, "program_status": 1}, "retirements": 10},
                   "negative", {"status": "RELEASE_BLOCKED", "blockers": blockers,
                                "evidence_receipts_verified": 1},
                   *(["physical"] * len(profile.PHYSICAL)), "g8", "g10"]
        self.process.side_effect = [
            subprocess.CompletedProcess([], int(i == 7), (o if isinstance(o, str) else json.dumps(o)).encode(), b"")
            for i, o in enumerate(outputs)]
        argv = ["profile", "--checkout", str(self.checkout), "--spec", ".", "--hardware", ".", "--vivado", "."]
        if enabled:
            argv.append("--board")
        with patch.object(sys, "argv", argv), patch.object(profile, "board_audit_result", return_value=({}, "src")), \
                patch.object(profile, "run_board") as live:
            self.assertEqual(profile.main(), 0)
        if enabled:
            live.assert_called_once()
            self.assertEqual(live.call_args.args[0], self.checkout)
        else:
            live.assert_not_called()
        self.remote.assert_not_called()
        result = json.loads(next(self.root.glob("evidence/k9-*/receipt.json")).read_bytes())
        self.assertEqual(set(result["v2_board_reaudit"]), set(profile.V2_BOARD))
        if not enabled:
            self.assertNotIn("board", result)

    def test_wrong_installed_runner_stops_before_upload(self):
        self.remote.return_value = 0, "wrong runner\nclock\nkernel", ""
        with patch.object(sys, "argv", ["board"]), patch.object(board, "plan") as plan:
            self.assertEqual(board.main(), 1)
        plan.assert_not_called()
        self.process.assert_not_called()
        self.remote.assert_called_once()
        self.assertIn("sudo -n", self.remote.call_args.args[0])
        self.assertIn("BatchMode=yes", board.KEY)

    def test_upload_timeout_cleans_folder(self):
        folder = "/home/xilinx/fv2_run_1234abcd"
        self.remote.side_effect = [(0, board.RUNNER_SHA256 + " runner\nclock\nkernel", ""),
                                   (0, folder, ""), (0, "", "")]
        self.process.side_effect = subprocess.TimeoutExpired("scp", 300)
        with patch.object(sys, "argv", ["board"]), patch.object(board, "plan") as plan, \
                patch.object(board, "bundle", return_value={"load.hex": "digest"}):
            plan.return_value = [("sdk", "halt", None, [], 0, {"load_sha256": "digest"})]
            self.assertEqual(board.main(), 1)
        self.assertEqual(len(plan.call_args.args[0].cases), 17)
        self.assertIn("os_seq", plan.call_args.args[0].cases)
        self.assertEqual(self.remote.call_args.args[0], "rm -r -- " + folder)

    def test_extras_cannot_replace_pins_or_escape(self):
        for bad in [*review.RECEIPTS, *review.OS_SEQ_RECEIPTS, "../outside", ""]:
            with self.assertRaises(ValueError):
                review.extra_receipts([bad], {})

    def test_profile_links_both_receipts_and_rejects_swapped_digest(self):
        audit_id = self.run_id.replace("board-", "board-reaudit-")
        result = {"steps": {}}
        cases = {case: {"verdict": "PASS"} for case in board.DEFAULT_CASES}

        def call(name, argv, cwd, timeout, check):
            self.assertEqual(cwd, self.checkout)
            result["steps"][name] = {"exit": 0}
            if name == "board":
                self.assertEqual(argv[2:], [str(cwd / "tests/run_v2_board.py")])
                run = self.run_id
                record = {"cases": cases}
            else:
                self.assertEqual(argv[2:], [str(cwd / "tests/run_v2_board_reaudit.py"), "--extra-run", self.run_id])
                run = audit_id
                digest = sha256((self.evidence / self.run_id / "receipt.json").read_bytes()).hexdigest()
                record = {"receipts": {self.run_id: {"cases": cases, "receipt_sha256": digest if valid else "wrong"}}}
            folder = self.evidence / run
            folder.mkdir()
            (folder / "receipt.json").write_text(json.dumps(dict(record, run_id=run, exit=0)))
            return f"sdk PASS\nos_seq PASS\n{run} 0\n".encode()

        valid = True
        profile.run_board(self.checkout, "python", call, result)
        for name in ("board", "board_reaudit"):
            child = result[name]
            saved = self.root / "evidence" / child["run_id"] / "receipt.json"
            self.assertEqual(child["receipt_sha256"], sha256(saved.read_bytes()).hexdigest())
        valid = False
        self.run_id = self.run_id.replace("abcd", "abce")
        audit_id = audit_id.replace("abcd", "abce")
        with self.assertRaisesRegex(ValueError, "did not verify"):
            profile.run_board(self.checkout, "python", call, result)
