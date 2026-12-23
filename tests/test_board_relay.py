import ast
import hashlib
import hmac
import http.client
import io
import json
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import board_relay  # noqa: E402

# As the agent starts it. On a Windows without a WSL distribution "bash" is found but only prints how to install one.
BASH = shutil.which("bash") and subprocess.run(["bash", "-c", "echo works"], capture_output=True).stdout == b"works\n"


class DeliveryTests(unittest.TestCase):
    def run_agent(self, failures):
        def job(n, cmd):
            body = json.dumps(dict(n=n, cmd=cmd, timeout=30)).encode()
            return io.BytesIO(hmac.new(b"key", board_relay.JOB + body, hashlib.sha256).hexdigest().encode()
                              + b"\n" + body)

        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        keyfile = Path(temp.name) / "key"
        keyfile.write_bytes(b"key")

        replies = [job(1, "work"), *[OSError("offline") for _ in range(failures)],
                   io.BytesIO(), job(2, "__exit__"), io.BytesIO(), SystemExit(99)]
        with patch.object(sys, "argv", ["agent", "http://mock", str(keyfile)]), \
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


class LocalRelay(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        (self.folder / "key").write_text("k" * 64, encoding="ascii")
        self.relay = board_relay
        folder = patch.object(board_relay, "FOLDER", self.folder)
        folder.start()
        self.addCleanup(folder.stop)
        server = board_relay._server(0, "127.0.0.1", "http://localhost")
        self.addCleanup(server.server_close)
        self.address = server.server_address
        self.url = "http://%s:%d" % self.address
        thread = threading.Thread(target=server.serve_forever, args=(0.05,), daemon=True)
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(server.shutdown)


class InputTests(LocalRelay):
    def put(self, length, data=b"", chunked=False):
        with socket.create_connection(self.address, timeout=5) as conn:
            headers = ["PUT /result HTTP/1.1", "Host: localhost"]
            if length is not None:
                headers.append("Content-Length: " + length)
            if chunked:
                headers.append("Transfer-Encoding: chunked")
            conn.sendall(("\r\n".join(headers) + "\r\n\r\n").encode() + data)
            conn.shutdown(socket.SHUT_WR)
            with http.client.HTTPResponse(conn) as response:
                response.begin()
                return response.status

    def test_invalid_uploads_leave_inbox_empty(self):
        for length, expected in [(None, 411), ("", 400), ("-1", 400), ("+1", 400), ("1_0", 400),
                                 ("abc", 400), ("9" * 5000, 413), (str(board_relay.MAX_UPLOAD_BYTES + 1), 413)]:
            with self.subTest(length=length):
                self.assertEqual(self.put(length), expected)
        self.assertEqual(self.put(None, b"0\r\n\r\n", chunked=True), 411)
        self.assertEqual(self.put("0", chunked=True), 400)
        self.assertEqual(self.put("0\r\nContent-Length: 1"), 400)
        self.assertEqual(list((self.folder / "inbox").iterdir()), [])

    def test_complete_and_truncated_uploads(self):
        target = self.folder / "inbox/result"
        self.assertEqual(self.put("4", b"xyz"), 400)
        self.assertEqual(list(target.parent.iterdir()), [])
        with patch.object(board_relay, "MAX_UPLOAD_BYTES", 3):
            self.assertEqual(self.put("003", b"abc"), 201)
        self.assertEqual(target.read_bytes(), b"abc")
        self.assertEqual(self.put("0"), 409)  # a delivered file is never replaced
        self.assertEqual(target.read_bytes(), b"abc")
        self.assertEqual(list(target.parent.iterdir()), [target])

    def test_storage_errors_clean_only_own_staging_file(self):
        target = self.folder / "inbox/result"
        staged = target.with_suffix(".part")
        with patch.object(board_relay.os, "link", side_effect=OSError("taken")):  # fail after writing
            self.assertEqual(self.put("1", b"a"), 500)
        self.assertFalse(staged.exists())
        self.assertFalse(target.exists())
        staged.write_bytes(b"other upload")
        self.assertEqual(self.put("1", b"a"), 500)
        self.assertEqual(staged.read_bytes(), b"other upload")

    def test_agent_python36_syntax(self):
        ast.parse(board_relay.AGENT, feature_version=(3, 6))

    def test_malformed_job_stops_before_execution(self):
        job = dict(n=7, cmd="work", timeout=30)
        bodies = [b"\xff", b"{", b"[]", b'{"n":7,"cmd":"work","timeout":NaN}']
        bodies.extend(json.dumps({k: v for k, v in job.items() if k != missing}).encode() for missing in job)
        files = [b"no separator", b"\xff\n{}"]
        for body in bodies:
            signature = hmac.new(b"k" * 64, board_relay.JOB + body, hashlib.sha256).hexdigest()
            files.append(signature.encode() + b"\n" + body)
        for raw in files:
            keyfile = self.folder / "agent-key"
            keyfile.write_text("k" * 64, encoding="ascii")
            with self.subTest(raw=raw), patch.object(sys, "argv", ["agent", self.url, str(keyfile), "7"]), \
                    patch.object(sys, "stdout", io.StringIO()) as stdout, patch.object(subprocess, "run") as run, \
                    patch("time.sleep", side_effect=AssertionError("unexpected retry")):
                (self.folder / "serve/job-7.json").write_bytes(raw)
                with self.assertRaises(SystemExit) as error:
                    exec(board_relay.AGENT, {})
                self.assertEqual(error.exception.code, 2)
                self.assertEqual(stdout.getvalue(), "rejected job 7\n")
                run.assert_not_called()
                self.assertEqual(list((self.folder / "inbox").iterdir()), [])


@unittest.skipUnless(BASH, "the agent runs jobs with bash")
class RelayTests(LocalRelay):
    def agent(self, key):
        keyfile = self.folder / "agent-key"
        keyfile.write_text(key, encoding="ascii")
        return subprocess.Popen([sys.executable, str(self.folder / "serve/agent.py"), self.url, str(keyfile)],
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
            agent.communicate()

    def test_agent_rejects_a_job_signed_with_another_key(self):
        agent = self.agent("x" * 64)
        try:
            with self.assertRaises(TimeoutError):
                self.relay.remote("echo never", -55)
            self.assertEqual(agent.wait(30), 2)
        finally:
            agent.kill()
            agent.communicate()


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
