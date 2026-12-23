"""Board transport through a root shell the owner opened in the board's Jupyter (ADR 0044).

Used instead of the SSH key and sudo rule of ADR 0024 when FV_BOARD_RELAY is set. The host serves numbered,
HMAC-signed jobs from a local folder over plain HTTP on the board's private link; AGENT (started by hand in the owner's
root shell, with the key on its command line) fetches each job in order, checks the signature, runs it and uploads a
signed result. Files reach the board as hash-named blobs that the board checks with sha256sum before use.

    FV_BOARD_RELAY=http://192.168.2.1:48232   the relay as the board sees it
    FV_BOARD_RELAY_DIR=<folder>               serve/ and inbox/ of the relay, and the key file
"""
import hashlib
import hmac
import json
import os
import secrets
import shlex
import shutil
import subprocess
import threading
import time
from pathlib import Path

RELAY = os.environ.get("FV_BOARD_RELAY", "")
FOLDER = Path(os.environ.get("FV_BOARD_RELAY_DIR", ".")) if RELAY else None
MAX_UPLOAD_BYTES = 64 * 1024 * 1024
MAX_INBOX_BYTES = 1024 * 1024 * 1024
# Signatures name what they sign, so a signed answer can never be read as a signed job or the other way round.
JOB, ANSWER = b"fv-relay-job\n", b"fv-relay-answer\n"


def enabled():
    return bool(RELAY)


def _key():
    return (FOLDER / "key").read_text(encoding="ascii").strip().encode()


def _restrict(path):
    """Leave only the current user on the file: 0600, or on Windows an ACL without inherited entries."""
    if os.name != "nt":
        os.chmod(path, 0o600)
        return
    # Bytes, because the account name before the SID may be in any code page.
    row = subprocess.run(["whoami", "/user", "/fo", "csv", "/nh"], check=True, capture_output=True).stdout
    sid = row.strip().rsplit(b",", 1)[1].strip(b'"').decode("ascii")
    # /inheritance:r takes away only what the folder gives, so first /reset drops the entries of the file itself.
    for change in (["/reset"], ["/inheritance:r", "/grant:r", f"*{sid}:F"]):
        subprocess.run(["icacls", str(path), *change], check=True, capture_output=True)


def ensure_key():
    """Create the session key, or keep the existing one. The file is restricted before the key is written to it."""
    path = FOLDER / "key"
    FOLDER.mkdir(parents=True, exist_ok=True)
    path.touch(mode=0o600)
    _restrict(path)
    if not path.stat().st_size:
        path.write_text(secrets.token_hex(32), encoding="ascii")


def _sign(kind, body):
    return hmac.new(_key(), kind + body, hashlib.sha256).hexdigest()


def _next_number():
    counter = FOLDER / "seq"
    number = int(counter.read_text()) + 1 if counter.exists() else 1
    counter.write_text(str(number))
    return number


def remote(command, timeout=300):
    number = _next_number()
    body = json.dumps({"n": number, "cmd": command, "timeout": timeout}).encode()
    staged = FOLDER / "serve" / f"job-{number}.tmp"
    staged.write_bytes(_sign(JOB, body).encode() + b"\n" + body)
    staged.replace(FOLDER / "serve" / f"job-{number}.json")
    answer = FOLDER / "inbox" / f"out-{number}.json"
    deadline = time.monotonic() + timeout + 60
    while not answer.exists():
        if time.monotonic() > deadline:
            raise TimeoutError(f"board agent did not answer job {number}")
        time.sleep(0.3)
    mac, _, raw = answer.read_bytes().partition(b"\n")
    if not hmac.compare_digest(mac, _sign(ANSWER, raw).encode()):
        raise ValueError(f"bad signature on the board's answer to job {number}")
    result = json.loads(raw)
    if result["n"] != number:
        raise ValueError(f"board answered job {result['n']} for {number}")
    return result["code"], result["out"], result["err"]


def upload(paths, folder):
    """Copy local files into the remote folder; the board checks each hash before keeping it."""
    steps = []
    for path in paths:
        digest = hashlib.sha256(Path(path).read_bytes()).hexdigest()
        shutil.copyfile(path, FOLDER / "serve" / f"blob-{digest}")
        target = shlex.quote(f"{folder}/{Path(path).name}")
        line = shlex.quote(f"{digest}  {folder}/{Path(path).name}")
        steps.append(f"curl -sf -o {target} {shlex.quote(f'{RELAY}/blob-{digest}')} && echo {line} | sha256sum -c --quiet")
    code, out, err = remote(" && ".join(steps), timeout=300)
    if code:
        raise ValueError(f"upload failed: {out}{err}")


def bootstrap_command(folder="/root/fv2_install", first=1):
    """The one line to type in the owner's root shell. It checks agent.py against the hash computed here before running
    it, and hands the key over in a 0600 file that the agent deletes after reading, so the key is not on the agent's
    command line (visible in the board's process list) or in the shell history (the line starts with a space)."""
    agent = hashlib.sha256(AGENT.encode()).hexdigest()
    d, r = shlex.quote(folder), shlex.quote(RELAY)
    return (f" umask 077; mkdir -p {d} && cd {d} && curl -sf -o agent.py {r}/agent.py && "
            f"echo '{agent}  agent.py' | sha256sum -c --quiet && printf %s {shlex.quote(_key().decode())} > key && "
            f"(nohup python3 agent.py {r} key {int(first)} >> agent.log 2>&1 &)")


def serve(port, host, origin="http://192.168.2.99:9090"):
    """The relay: GET serve/<name>, PUT inbox/<name>; names are plain file names only."""
    with _server(port, host, origin) as server:
        server.serve_forever()


def _server(port, host, origin):
    import http.server
    import re
    name = re.compile(r"[A-Za-z0-9_-][A-Za-z0-9_.-]{0,119}")
    uploads = threading.BoundedSemaphore(2)

    class Handler(http.server.BaseHTTPRequestHandler):
        def head(self, code, length=0):
            self.send_response(code)
            self.send_header("Access-Control-Allow-Origin", origin)
            self.send_header("Content-Length", str(length))
            self.end_headers()

        def do_GET(self):
            path = FOLDER / "serve" / self.path.lstrip("/")
            if not name.fullmatch(self.path.lstrip("/")) or not path.is_file():
                return self.head(404)
            data = path.read_bytes()
            self.head(200, len(data))
            self.wfile.write(data)

        def do_PUT(self):
            if not name.fullmatch(self.path.lstrip("/")) or self.path.endswith(".part"):
                return self.head(400)
            if (FOLDER / "inbox" / self.path.lstrip("/")).exists():
                return self.head(409)  # never replace a delivered file
            lengths = self.headers.get_all("Content-Length")
            if not lengths:
                return self.head(411)
            length = lengths[0].strip(" \t")
            if len(lengths) != 1 or "Transfer-Encoding" in self.headers or not re.fullmatch("[0-9]+", length):
                return self.head(400)
            # Bound the conversion even for a header with thousands of digits.
            length = length.lstrip("0") or "0"
            if len(length) > len(str(MAX_UPLOAD_BYTES)):
                return self.head(413)
            size = int(length)
            used = sum(f.stat().st_size for f in (FOLDER / "inbox").iterdir() if f.is_file())
            if size > MAX_UPLOAD_BYTES or used + size > MAX_INBOX_BYTES:
                return self.head(413)
            if not uploads.acquire(blocking=False):
                return self.head(503)
            try:
                return self.store(size)
            finally:
                uploads.release()

        def store(self, size):
            data = self.rfile.read(size)
            if len(data) != size:
                return self.head(400)
            target = FOLDER / "inbox" / self.path.lstrip("/")
            staged = target.with_name(target.name + ".part")
            try:
                output = staged.open("xb")
                try:
                    with output:
                        if output.write(data) != size:
                            raise OSError("short write")
                    os.link(staged, target)  # fails if the name was taken meanwhile; never overwrites
                    staged.unlink()
                except OSError:
                    staged.unlink(missing_ok=True)
                    raise
            except OSError:
                return self.head(500)
            self.head(201)

        def log_message(self, *args):
            pass

    for sub in ("serve", "inbox"):
        (FOLDER / sub).mkdir(parents=True, exist_ok=True)
    (FOLDER / "serve" / "agent.py").write_text(AGENT, encoding="utf-8", newline="\n")
    return http.server.ThreadingHTTPServer((host, port), Handler)


AGENT = r'''# Board side of tests/board_relay.py (Python 3.6). Usage: python3 agent.py RELAY KEY_FILE [FIRST_JOB]
# The key file is read once and deleted, so the key is never on the command line.
import hashlib, hmac, json, os, subprocess, sys, time, urllib.request
relay = sys.argv[1]
with open(sys.argv[2], "rb") as f:
    key = f.read().strip()
os.unlink(sys.argv[2])
n = int(sys.argv[3]) if len(sys.argv) > 3 else 1
JOB, ANSWER = b"fv-relay-job\n", b"fv-relay-answer\n"
sign = lambda kind, body: hmac.new(key, kind + body, hashlib.sha256).hexdigest()
def reject_constant(value):
    raise ValueError("invalid JSON number")

while True:
    try:
        raw = urllib.request.urlopen("%s/job-%d.json" % (relay, n), timeout=10).read()
    except Exception:
        time.sleep(0.3)
        continue
    try:
        mac, body = raw.split(b"\n", 1)
        if not hmac.compare_digest(mac, sign(JOB, body).encode()):
            raise ValueError("bad signature")
        job = json.loads(body.decode(), parse_constant=reject_constant)
        if (not isinstance(job, dict) or type(job.get("n")) is not int or job["n"] != n
                or not isinstance(job.get("cmd"), str) or "\x00" in job["cmd"]
                or type(job.get("timeout")) not in (int, float)):
            raise ValueError("invalid job")
    except (ValueError, RecursionError):
        print("rejected job", n, flush=True)
        sys.exit(2)
    if job["cmd"] == "__exit__":
        result = {"n": n, "code": 0, "out": "bye", "err": ""}
    else:
        try:
            done = subprocess.run(["bash", "-c", job["cmd"]], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                  timeout=job["timeout"])
            result = {"n": n, "code": done.returncode, "out": done.stdout.decode("utf-8", "replace"),
                      "err": done.stderr.decode("utf-8", "replace")}
        except subprocess.TimeoutExpired:
            result = {"n": n, "code": 124, "out": "", "err": "timeout"}
    out = json.dumps(result).encode()
    request = urllib.request.Request("%s/out-%d.json" % (relay, n), data=sign(ANSWER, out).encode() + b"\n" + out,
                                     method="PUT")
    # Retry only delivery of the signed bytes, never the command.
    for attempt in range(5):
        try:
            urllib.request.urlopen(request, timeout=60).read()
            break
        except Exception as error:
            if attempt == 4:
                print("result delivery failed for job", n, "after 5 attempts:", error, file=sys.stderr)
                sys.exit(3)
            time.sleep(0.5)
    print("job", n, "exit", result["code"], flush=True)
    if job["cmd"] == "__exit__":
        break
    n += 1
'''


if __name__ == "__main__":
    import argparse
    cli = argparse.ArgumentParser(description="serve the relay for one board session")
    cli.add_argument("--host", default="192.168.2.1")
    cli.add_argument("--port", type=int, default=48232)
    cli.add_argument("--bootstrap", action="store_true",
                     help="print the line to type in the board root shell instead of serving")
    cli.add_argument("--first", type=int, default=1, help="with --bootstrap: first job number (restart after exit 3)")
    args = cli.parse_args()
    if args.bootstrap:
        print(bootstrap_command(first=args.first))
        raise SystemExit(0)
    ensure_key()
    serve(args.port, args.host)
