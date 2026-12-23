"""Security tests for the board relay (ADR 0044), written for the 2026-12-22 security review.

Threats covered: reading the key or other host files through the relay, writing outside inbox/ (for example a forged
job into serve/), replacing a delivered receipt, filling the host disk or memory, forging or replaying signed
messages, the key showing up on the agent's command line, shell injection through file names, and running a
swapped agent.py. Run: python -B -m unittest tests.test_board_relay_security
"""
import hashlib
import hmac
import http.client
import json
import shlex
import shutil
import socket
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
from test_board_relay import BASH  # noqa: E402

KEY = "5" * 64


class Relay(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name) / "relay"
        self.folder.mkdir()
        (self.folder / "key").write_text(KEY, encoding="ascii")
        (Path(temp.name) / "secret.txt").write_text("outside", encoding="ascii")
        folder = patch.object(board_relay, "FOLDER", self.folder)
        folder.start()
        self.addCleanup(folder.stop)
        server = board_relay._server(0, "127.0.0.1", "http://localhost")
        self.addCleanup(server.server_close)
        self.address = server.server_address
        self.url = "http://%s:%d" % self.address
        relay = patch.object(board_relay, "RELAY", self.url)
        relay.start()
        self.addCleanup(relay.stop)
        thread = threading.Thread(target=server.serve_forever, args=(0.05,), daemon=True)
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(server.shutdown)

    def raw(self, method, path, body=b"", headers=None):
        with socket.create_connection(self.address, timeout=10) as conn:
            lines = [f"{method} {path} HTTP/1.1", "Host: localhost"]
            if method == "PUT":
                lines.append(f"Content-Length: {len(body)}")
            lines += [f"{k}: {v}" for k, v in (headers or {}).items()]
            conn.sendall(("\r\n".join(lines) + "\r\n\r\n").encode() + body)
            with http.client.HTTPResponse(conn) as response:
                response.begin()
                return response.status, response.read()


class FileAccess(Relay):
    PATHS = ["/key", "/../key", "/..%2fkey", "/%2e%2e/key", "/..\\key", "/..", "/.", "//key", "/serve/../key",
             "/../../secret.txt", "/..%5ckey", "/inbox/x", "/C:/Windows/win.ini", "/%00", "/agent.py/../../key",
             "/.key", "/seq"]

    def test_get_never_leaves_serve(self):
        for path in self.PATHS:
            with self.subTest(path=path):
                status, body = self.raw("GET", path)
                self.assertEqual(status, 404)
                self.assertNotIn(KEY.encode(), body)

    def test_nothing_served_holds_the_key(self):
        for f in (self.folder / "serve").iterdir():
            status, body = self.raw("GET", "/" + f.name)
            self.assertEqual(status, 200)
            self.assertNotIn(KEY.encode(), body)

    def test_put_stays_in_inbox(self):
        for path in ["/../serve/job-1.json", "/..%2fserve%2fjob-1.json", "/../key", "/..", "/x.part", "/.hidden",
                     "/a/b", "/" + "a" * 121]:
            with self.subTest(path=path):
                self.assertEqual(self.raw("PUT", path, b"x")[0], 400)
        self.assertFalse((self.folder / "serve/job-1.json").exists())
        self.assertEqual((self.folder / "key").read_text(encoding="ascii"), KEY)
        self.assertEqual(list((self.folder / "inbox").iterdir()), [])

    def test_delivered_receipt_is_never_replaced(self):
        self.assertEqual(self.raw("PUT", "/B10-receipts.jsonl", b"real")[0], 201)
        self.assertEqual(self.raw("PUT", "/B10-receipts.jsonl", b"forged")[0], 409)
        self.assertEqual((self.folder / "inbox/B10-receipts.jsonl").read_bytes(), b"real")


class Resources(Relay):
    def test_inbox_quota(self):
        with patch.object(board_relay, "MAX_INBOX_BYTES", 10):
            self.assertEqual(self.raw("PUT", "/a", b"123456")[0], 201)
            self.assertEqual(self.raw("PUT", "/b", b"123456")[0], 413)
        self.assertFalse((self.folder / "inbox/b").exists())

    def test_at_most_two_bodies_in_memory(self):
        slow = []
        for name in ("s1", "s2"):
            conn = socket.create_connection(self.address, timeout=10)
            conn.sendall(f"PUT /{name} HTTP/1.1\r\nHost: x\r\nContent-Length: 4\r\n\r\nab".encode())
            slow.append(conn)
        time.sleep(0.5)
        try:
            self.assertEqual(self.raw("PUT", "/third", b"x")[0], 503)
        finally:
            for conn in slow:
                conn.sendall(b"cd")
                conn.close()
        deadline = time.monotonic() + 5
        while not (self.folder / "inbox/s2").exists() and time.monotonic() < deadline:
            time.sleep(0.05)
        self.assertEqual(self.raw("PUT", "/third", b"x")[0], 201)


class Signatures(Relay):
    def answer(self, n, key=KEY, kind=board_relay.ANSWER):
        body = json.dumps(dict(n=n, code=0, out="ok", err="")).encode()
        mac = hmac.new(key.encode(), kind + body, hashlib.sha256).hexdigest().encode()
        (self.folder / "inbox" / f"out-{n}.json").write_bytes(mac + b"\n" + body)

    def test_answer_with_another_key(self):
        self.answer(1, key="6" * 64)
        with self.assertRaisesRegex(ValueError, "bad signature"):
            board_relay.remote("true", -55)

    def test_signed_job_reflected_as_answer(self):
        (self.folder / "seq").write_text("0")
        body = json.dumps(dict(n=1, code=0, out="ok", err="")).encode()
        mac = hmac.new(KEY.encode(), board_relay.JOB + body, hashlib.sha256).hexdigest().encode()
        (self.folder / "inbox/out-1.json").write_bytes(mac + b"\n" + body)
        with self.assertRaisesRegex(ValueError, "bad signature"):
            board_relay.remote("true", -55)

    def test_answer_replayed_for_another_job(self):
        body = json.dumps(dict(n=7, code=0, out="ok", err="")).encode()
        mac = hmac.new(KEY.encode(), board_relay.ANSWER + body, hashlib.sha256).hexdigest().encode()
        (self.folder / "inbox/out-1.json").write_bytes(mac + b"\n" + body)
        with self.assertRaisesRegex(ValueError, "answered job 7"):
            board_relay.remote("true", -55)

    def test_agent_refuses_an_answer_signature_on_a_job(self):
        body = json.dumps(dict(n=1, cmd="touch pwned", timeout=5)).encode()
        mac = hmac.new(KEY.encode(), board_relay.ANSWER + body, hashlib.sha256).hexdigest().encode()
        (self.folder / "serve/job-1.json").write_bytes(mac + b"\n" + body)
        keyfile = self.folder / "agent-key"
        keyfile.write_text(KEY, encoding="ascii")
        with patch.object(sys, "argv", ["agent", self.url, str(keyfile)]), patch.object(subprocess, "run") as run, \
                patch("sys.stdout"):
            with self.assertRaises(SystemExit) as stop:
                exec(board_relay.AGENT, {})
        self.assertEqual(stop.exception.code, 2)
        run.assert_not_called()


class KeyHandling(Relay):
    def test_agent_reads_and_deletes_the_key_file(self):
        keyfile = self.folder / "agent-key"
        keyfile.write_text(KEY, encoding="ascii")
        agent = subprocess.Popen([sys.executable, str(self.folder / "serve/agent.py"), self.url, str(keyfile)],
                                 stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        try:
            self.assertNotIn(KEY, " ".join(agent.args))
            self.assertEqual(board_relay.remote("__exit__", 30), (0, "bye", ""))
            self.assertEqual(agent.wait(30), 0)
            self.assertFalse(keyfile.exists())
        finally:
            agent.kill()
            agent.communicate()

    def test_key_file_is_for_the_current_user_only(self):
        path = self.folder / "key"
        path.write_bytes(b"")
        if sys.platform == "win32":  # an entry of the file itself, not of its folder: everyone may read
            subprocess.run(["icacls", str(path), "/grant", "*S-1-1-0:R"], capture_output=True, check=True)
        board_relay.ensure_key()
        key = path.read_text(encoding="ascii")
        self.assertRegex(key, "^[0-9a-f]{64}$")
        if sys.platform == "win32":
            entries = subprocess.run(["icacls", str(path)], capture_output=True, check=True).stdout
            entries = [line for line in entries.splitlines() if b":(" in line]
            self.assertEqual(len(entries), 1, entries)
            self.assertNotIn(b"(I)", entries[0])  # nothing inherited from the folder
        else:
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        board_relay.ensure_key()  # a second start keeps the session key
        self.assertEqual(path.read_text(encoding="ascii"), key)

    def test_no_key_is_written_when_the_file_cannot_be_restricted(self):
        path = self.folder / "key"
        path.unlink()
        with patch.object(board_relay, "_restrict", side_effect=OSError("no ACL")), self.assertRaises(OSError):
            board_relay.ensure_key()
        self.assertEqual(path.read_bytes(), b"")

    def test_upload_quotes_file_names(self):
        temp = Path(tempfile.mkdtemp(dir=self.folder))
        evil = temp / "a; touch PWNED; $(id)"
        evil.write_bytes(b"data")
        with patch.object(board_relay, "remote", return_value=(0, "", "")) as remote:
            board_relay.upload([evil], "/tmp/x y")
        command = remote.call_args.args[0]
        tokens = shlex.split(command)
        self.assertIn("/tmp/x y/a; touch PWNED; $(id)", tokens)
        self.assertNotIn("touch", tokens)


@unittest.skipUnless(BASH and shutil.which("curl"), "needs bash and curl")
class Bootstrap(Relay):
    def run_bootstrap(self, folder):
        command = board_relay.bootstrap_command(folder.as_posix())
        self.assertTrue(command.startswith(" "))  # kept out of the shell history
        # Full path: on Windows a bare "bash" can start the WSL bash, which cannot see this loopback server.
        command = command.replace("python3", shlex.quote(Path(sys.executable).as_posix()))
        return subprocess.run([shutil.which("bash"), "-c", command],
                              capture_output=True, text=True, timeout=60)

    def test_agent_starts_and_key_file_goes(self):
        board = Path(tempfile.mkdtemp(dir=self.folder))
        done = self.run_bootstrap(board)
        self.assertEqual(done.returncode, 0, done.stderr + done.stdout + board_relay.bootstrap_command(board.as_posix()))
        self.assertEqual(board_relay.remote("echo hi", 30)[:2], (0, "hi\n"))
        self.assertEqual(board_relay.remote("__exit__", 30)[1], "bye")
        self.assertFalse((board / "key").exists())

    def test_swapped_agent_is_not_run(self):
        board = Path(tempfile.mkdtemp(dir=self.folder))
        (self.folder / "serve/agent.py").write_text("open('PWNED', 'w')\n", encoding="utf-8")
        done = self.run_bootstrap(board)
        self.assertNotEqual(done.returncode, 0)
        time.sleep(1)
        self.assertFalse((board / "PWNED").exists())
        self.assertFalse((board / "key").exists())


if __name__ == "__main__":
    unittest.main()
