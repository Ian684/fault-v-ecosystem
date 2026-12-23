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
from run_scenario_a_repro import never_run
from run_scenario_b_gpio import HOST

EVIDENCE = board.ROOT / "evidence"
CPU_PACKAGE = "studio-native-6de9bfd816794e6bbdc0cddbd10b35dd"         # pu3_gap as in the audit of the CPU packages


class ReleaseProfileTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()               # the profile resolves its paths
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
        self.relay = stack.enter_context(patch.object(board.board_relay, "enabled", return_value=False))
        self.process = stack.enter_context(patch.object(subprocess, "run"))
        self.run_id = "k7-v2-board-20261217T000000Z-1234abcd"

    def test_default_stops_after_archived_audits(self):
        self.check_profile(False)

    def test_explicit_board_after_adr_0032(self):
        self.check_profile(True)

    def test_every_result_of_the_checkout_counts(self):
        wrong = {"compile-pu3_gap-scalar": ({}, b"x", "scalar package differs"), "compile-pu3_gap-engine": ({}, b"x", "engine package differs"),
                 "clock-pu3_gap": ({"logits": [1]}, None, "does not run as it did"),
                 "compile-v2": ({}, b"x", "differs from the RTL-verified one or is not proven"),
                 "prove-v2": ({"result": "NOT_PROVEN"}, None, "or is not proven"),
                 "os-build": ({"package_sha256": "x"}, None, "FaultOS package differs"),
                 "os-sim": ({"halt": [1]}, None, "did not complete in FaultSim"),
                 "os-sim ": ({"retirements": 1}, None, "does not run as it did"),
                 "os-sim  ": ({"timing": {"cycles": 1}}, None, "does not run as it did"),
                 "release-check": ({"status": "RELEASE_CANDIDATE"}, None, "contradicts itself")}
        for step, (change, file, reason) in wrong.items():
            step = step.strip()
            with self.subTest(step):
                shutil.rmtree(self.evidence)
                self.evidence.mkdir()
                shutil.rmtree(self.root / "evidence")
                (self.root / "evidence").mkdir()
                result = self.check_profile(False, step, change, file)
                self.assertEqual(result["exit"], 1)
                self.assertRegex(result["error"], reason)
        self.assertTrue((self.root / "evidence/negative/receipt.json").is_file())           # made in the checkout before the last failure

    def test_a_test_that_no_host_ran(self):
        windows = b"SKIPPED test_a.T.test: 'r'\r\nSKIPPED test_own.T.test: 'r'\r\nSKIPPED test_b.T.test: 'r'\r\nOK\r\n"
        linux = b"SKIPPED test_own.T.test: 'r'\nSKIPPED test_c.T.test: 'r'\nSKIPPED test_a.T.test: 'other'\nOK\n"
        self.assertEqual(never_run((windows, linux)), ["test_a.T.test", "test_own.T.test"])
        self.assertEqual(never_run((windows, linux), {"test_own"}), ["test_a.T.test"])
        self.assertEqual(never_run((windows, b"OK\n")), [])

    def check_profile(self, enabled, wrong=None, change=None, file=None):
        """The profile with recorded outputs instead of processes; `wrong` names a step with another output or file."""
        def put(folder, **data):
            folder.mkdir(parents=True, exist_ok=True)
            (folder / "receipt.json").write_text(json.dumps(data))

        def archive(run, *names):
            for name in names:
                target = self.evidence / run / name
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy(EVIDENCE / run / name, target)

        put(self.root / "evidence/scenario", exit=0, host_test_counts={}, runs=[], matching={"package_sha256": "test"})
        audit = json.loads((EVIDENCE / profile.AUDIT / "receipt.json").read_bytes())
        put(self.evidence / profile.AUDIT, **{**audit, "models": {"pu3_gap": audit["models"]["pu3_gap"]}})
        archive(HOST, "receipt.json")
        archive(profile.ENGINE, "receipt.json", "pu3_gap/gpio-input.bin")
        archive(profile.V2_CASE[0], "receipt.json")
        archive(profile.OS_RTL, "receipt.json")
        system = json.loads((self.evidence / profile.OS_RTL / "receipt.json").read_bytes())["faultos"]
        rtl = json.loads((self.evidence / profile.ENGINE / "receipt.json").read_bytes())["networks"]["pu3_gap"]
        case = json.loads((self.evidence / profile.V2_CASE[0] / "receipt.json").read_bytes())["models"]["pu3_gap"]
        load = b"a load list\n"
        case["load_sha256"] = sha256(load).hexdigest()
        put(self.evidence / profile.V2_CASE[0], models={"pu3_gap": case})
        for old in profile.PHYSICAL:
            put(self.evidence / old, run_id=old)
        blockers = {"board": "required"}
        if not enabled:
            blockers["h2"] = "required"
        packages = {backend: (EVIDENCE / folder / "firmware.fvp").read_bytes()
                    for backend, folder in (("scalar", CPU_PACKAGE), ("engine", f"{profile.ENGINE}/pu3_gap"))}
        # (step, output, file that the step writes into its new folder)
        steps = iter([("main-head", "head"), ("checkout-head", "head"), ("checkout-clean", ""), ("scenario-a", {"run_id": "scenario"}),
                      ("compile-pu3_gap-scalar", {}, ("--out", "firmware.fvp", packages["scalar"])),
                      ("compile-pu3_gap-engine", {}, ("--out", "firmware.fvp", packages["engine"])),
                      ("clock-pu3_gap", {"logits": rtl["logits"], "timing": {"gpio_1_to_2_cycles": rtl["windows"]}}),
                      ("compile-v2", {"imem_words": 1}, ("--output-dir", "load.hex", load)),
                      ("prove-v2", {"result": "PROVEN", "load_sha256": case["load_sha256"], "claim": "every input"}),
                      ("os-build", {"package_sha256": system["package_sha256"]}),
                      ("os-sim", {"halt": [9], "output": {"uart_data": 73, "program_status": 1},
                                  "retirements": system["retired"], "timing": {"cycles": system["cycles"]}}),
                      ("integration-negative", "negative"),
                      ("release-check", {"status": "RELEASE_BLOCKED", "blockers": blockers, "evidence_receipts_verified": 1}),
                      *([("physical", "physical")] * len(profile.PHYSICAL)), ("g8", "g8"), ("g10", "g10")])

        def process(command, **_):
            step, output, *written = next(steps)
            if step == wrong:
                output = {**output, **change}
            if step in ("integration-negative", "physical", "g8", "g10"):
                put(self.evidence / output, run_id=output, **({"exit": 0} if output == "negative" else {}))
            for option, name, content in written:
                folder = Path(command[command.index(option) + 1])
                folder.mkdir()
                (folder / name).write_bytes(content if file is None or step != wrong else file)
            return subprocess.CompletedProcess([], int(step == "release-check"),
                                               (output if isinstance(output, str) else json.dumps(output)).encode(), b"")
        self.process.side_effect = process
        argv = ["profile", "--checkout", str(self.checkout), "--spec", ".", "--hardware", ".", "--vivado", "."]
        if enabled:
            argv.append("--board")
        with patch.object(sys, "argv", argv), patch.object(profile, "board_audit_result", return_value=({}, "src")), \
                patch.object(profile, "run_board") as live:
            code = profile.main()
        result = json.loads(next(self.root.glob("evidence/k9-*/receipt.json")).read_bytes())
        if wrong:
            return result
        self.assertEqual((code, result.get("error")), (0, None))
        if enabled:
            live.assert_called_once()
            self.assertEqual(live.call_args.args[0], self.checkout)
        else:
            live.assert_not_called()
        self.remote.assert_not_called()
        self.assertEqual(set(result["v2_board_reaudit"]), set(profile.V2_BOARD))
        # Runs made in the checkout are kept here, and what it had before is not copied.
        self.assertEqual({path.name for path in (self.root / "evidence").iterdir()}, {"scenario", result["run_id"], "negative", "physical", "g8", "g10"})
        self.assertEqual(result["scenario_b"]["pu3_gap"]["engine"]["cycles"], rtl["windows"])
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
        self.assertEqual(self.board_receipt()["cleanup"], {"sdk": "ok"})

    def board_receipt(self):
        return json.loads(next(self.evidence.glob("*/receipt.json")).read_bytes())

    def cleanup_failure(self, read_code, cleanup):
        self.remote.side_effect = [(0, board.RUNNER_SHA256 + " runner\nclock\nkernel", ""),
                                   (0, "/home/xilinx/fv2_run_1234abcd", ""), (0, "", ""),
                                   (read_code, "{}", "read failed" if read_code else ""), cleanup]
        self.process.return_value = subprocess.CompletedProcess([], 0)
        with patch.object(sys, "argv", ["board"]), patch.object(board, "plan") as plan, \
                patch.object(board, "bundle", return_value={"load.hex": "digest"}):
            plan.return_value = [("sdk", "halt", None, [], 0, {"load_sha256": "digest"})]
            self.assertEqual(board.main(), 1)
        return self.board_receipt()

    def test_retrieval_error_survives_cleanup_exception(self):
        record = self.cleanup_failure(1, TimeoutError("cleanup timeout"))
        self.assertIn("read failed", record["error"])
        self.assertEqual(record["cleanup"]["sdk"], "cleanup timeout")

    def test_cleanup_alone_fails_run(self):
        record = self.cleanup_failure(0, (1, "", "permission denied"))
        self.assertIn("permission denied", record["error"])
        self.assertIn("permission denied", record["cleanup"]["sdk"])

    def h2t_authorization(self, relay):
        self.relay.return_value = relay
        self.remote.return_value = 0, "wrong runner\nclock\nkernel", ""
        with patch.object(sys, "argv", ["board", "--target", board.H2T_TARGET]), \
                patch.object(board, "require_reviewed_runner_for_h2t"):
            self.assertEqual(board.main(), 1)
        record = self.board_receipt()
        self.assertEqual("relay" in record["board"]["transport"], relay)
        return record["authorization"]

    def test_relay_authorization(self):
        text = self.h2t_authorization(True)
        for phrase in ("ADR 0044", "root Jupyter shell", "HMAC-signed", "Nothing installed persistently",
                       "approval required per session"):
            self.assertIn(phrase, text)
        self.assertNotIn("credentials", text)

    def test_ssh_authorization(self):
        self.assertIn("ADR 0043: the owner types the board credentials", self.h2t_authorization(False))

    def test_extras_cannot_replace_pins_or_escape(self):
        for bad in [*review.RECEIPTS, "../outside", ""]:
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
