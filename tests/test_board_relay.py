import hashlib
import hmac
import importlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import board_relay  # noqa: E402


class DeliveryTests(unittest.TestCase):
    def run_agent(self, failures):
        def job(n, cmd):
            body = json.dumps(dict(n=n, cmd=cmd, timeout=30)).encode()
            return io.BytesIO(hmac.new(b"key", body, hashlib.sha256).hexdigest().encode() + b"\n" + body)

        replies = [job(1, "work"), *[OSError("offline") for _ in range(failures)],
                   io.BytesIO(), job(2, "__exit__"), io.BytesIO(), SystemExit(99)]
        with patch.object(sys, "argv", ["agent", "http://mock", "key"]), \
                patch("urllib.request.urlopen", side_effect=replies) as http, \
                patch("time.sleep") as sleep, patch.object(sys, "stderr", io.StringIO()) as stderr, \
                patch.object(subprocess, "run", return_value=subprocess.CompletedProcess([], 0, b"ok", b"")) as run:
            code = 0
            try:
                exec(board_relay.AGENT, {})
            except SystemExit as error:
                code = error.code
            run.assert_called_once()
            puts = [call.args[0].data for call in http.call_args_list if not isinstance(call.args[0], str)]
            self.assertEqual(puts[:failures + 1], [puts[0]] * min(5, failures + 1))
            self.assertEqual(sleep.call_count, min(4, failures))
            return code, stderr.getvalue(), len(puts)

    def test_retry_then_continue_to_exit_job(self):
        self.assertEqual(self.run_agent(2), (0, "", 4))

    def test_exhausted_delivery(self):
        code, error, count = self.run_agent(5)
        self.assertEqual((code, count), (3, 5))
        self.assertIn("delivery failed for job 1", error)


@unittest.skipUnless(shutil.which("bash"), "the agent runs jobs with bash")
class RelayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # One relay for the class: a second server on the same port would fail to bind.
        cls.folder = Path(tempfile.mkdtemp())
        (cls.folder / "key").write_text("k" * 64, encoding="ascii")
        os.environ.update(FV_BOARD_RELAY="http://127.0.0.1:48299", FV_BOARD_RELAY_DIR=str(cls.folder))
        cls.relay = importlib.reload(board_relay)
        threading.Thread(target=cls.relay.serve, args=(48299, "127.0.0.1"), daemon=True).start()
        time.sleep(0.5)

    @classmethod
    def tearDownClass(cls):
        for name in ("FV_BOARD_RELAY", "FV_BOARD_RELAY_DIR"):
            os.environ.pop(name)

    def setUp(self):
        # Each test starts its agent at job 1, so the job counter and folders start empty.
        for sub in ("serve", "inbox"):
            for path in (self.folder / sub).glob("*"):
                if path.name != "agent.py":
                    path.unlink()
        (self.folder / "seq").unlink(missing_ok=True)

    def agent(self, key):
        return subprocess.Popen([sys.executable, str(self.folder / "serve/agent.py"), "http://127.0.0.1:48299", key],
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT)

    def test_signed_jobs_run_in_order(self):
        agent = self.agent("k" * 64)
        try:
            self.assertEqual(self.relay.remote("echo one", 30)[:2], (0, "one\n"))
            self.assertEqual(self.relay.remote("exit 3", 30)[0], 3)
            self.assertEqual(self.relay.remote("__exit__", 30)[1], "bye")
            self.assertEqual(agent.wait(30), 0)
        finally:
            agent.kill()

    def test_agent_rejects_a_job_signed_with_another_key(self):
        agent = self.agent("x" * 64)
        try:
            with self.assertRaises(TimeoutError):
                self.relay.remote("echo never", -55)
            self.assertEqual(agent.wait(30), 2)
        finally:
            agent.kill()


class ReceiptNameTests(unittest.TestCase):
    def test_every_case_name_fits_the_runner_rule(self):
        # k8-v2-h2t-board-20261219T152950Z-6583c48f stopped on a 66-character receipt name the runner rejected.
        root = Path(__file__).resolve().parents[1]
        runner = (root / "packages/fault-sdk/v2_board_run.py").read_text(encoding="utf-8")
        self.assertIn('RECEIPT_NAME = re.compile(r"[A-Za-z0-9_-]{1,64}\\.jsonl")', runner)
        import run_v2_board as board
        for run_id in ("k7-v2-board-20261219T152950Z-6583c48f", "k8-v2-h2t-board-20261219T152950Z-6583c48f"):
            names = [board.receipt_file(run_id, i, case) for i, case in enumerate(board.H2T_CASES)]
            self.assertEqual(len(set(names)), len(names))
            self.assertTrue(all(board.RUNNER_RECEIPT_NAME.fullmatch(name) for name in names))


if __name__ == "__main__":
    unittest.main()
