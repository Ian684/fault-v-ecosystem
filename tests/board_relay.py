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
import shutil
import time
from pathlib import Path

RELAY = os.environ.get("FV_BOARD_RELAY", "")
FOLDER = Path(os.environ.get("FV_BOARD_RELAY_DIR", ".")) if RELAY else None


def enabled():
    return bool(RELAY)


def _key():
    return (FOLDER / "key").read_text(encoding="ascii").strip().encode()


def _sign(body):
    return hmac.new(_key(), body, hashlib.sha256).hexdigest()


def _next_number():
    counter = FOLDER / "seq"
    number = int(counter.read_text()) + 1 if counter.exists() else 1
    counter.write_text(str(number))
    return number


def remote(command, timeout=300):
    number = _next_number()
    body = json.dumps({"n": number, "cmd": command, "timeout": timeout}).encode()
    staged = FOLDER / "serve" / f"job-{number}.tmp"
    staged.write_bytes(_sign(body).encode() + b"\n" + body)
    staged.replace(FOLDER / "serve" / f"job-{number}.json")
    answer = FOLDER / "inbox" / f"out-{number}.json"
    deadline = time.monotonic() + timeout + 60
    while not answer.exists():
        if time.monotonic() > deadline:
            raise TimeoutError(f"board agent did not answer job {number}")
        time.sleep(0.3)
    mac, _, raw = answer.read_bytes().partition(b"\n")
    if not hmac.compare_digest(mac.decode(), _sign(raw)):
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
        target = f"{folder}/{Path(path).name}"
        steps.append(f"curl -sf -o {target} {RELAY}/blob-{digest} && echo '{digest}  {target}' | sha256sum -c --quiet")
    code, out, err = remote(" && ".join(steps), timeout=300)
    if code:
        raise ValueError(f"upload failed: {out}{err}")


def serve(port, host, origin="http://192.168.2.99:9090"):
    """The relay: GET serve/<name>, PUT inbox/<name>; names are plain file names only."""
    import http.server
    import re
    name = re.compile(r"[A-Za-z0-9_.-]{1,120}")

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
            if not name.fullmatch(self.path.lstrip("/")):
                return self.head(400)
            data = self.rfile.read(int(self.headers["Content-Length"]))
            staged = FOLDER / "inbox" / (self.path.lstrip("/") + ".part")
            staged.write_bytes(data)
            staged.replace(FOLDER / "inbox" / self.path.lstrip("/"))
            self.head(201)

        def log_message(self, *args):
            pass

    for sub in ("serve", "inbox"):
        (FOLDER / sub).mkdir(parents=True, exist_ok=True)
    (FOLDER / "serve" / "agent.py").write_text(AGENT, encoding="utf-8", newline="\n")
    http.server.ThreadingHTTPServer((host, port), Handler).serve_forever()


AGENT = r'''# Board side of tests/board_relay.py (Python 3.6). Usage: python3 agent.py RELAY KEY [FIRST_JOB]
import hashlib, hmac, json, subprocess, sys, time, urllib.request
relay, key = sys.argv[1], sys.argv[2].encode()
n = int(sys.argv[3]) if len(sys.argv) > 3 else 1
sign = lambda body: hmac.new(key, body, hashlib.sha256).hexdigest()
while True:
    try:
        raw = urllib.request.urlopen("%s/job-%d.json" % (relay, n), timeout=10).read()
    except Exception:
        time.sleep(0.3)
        continue
    mac, _, body = raw.partition(b"\n")
    job = json.loads(body.decode())
    if not hmac.compare_digest(mac.decode(), sign(body)) or job["n"] != n:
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
    request = urllib.request.Request("%s/out-%d.json" % (relay, n), data=sign(out).encode() + b"\n" + out,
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
    import secrets
    cli = argparse.ArgumentParser(description="serve the relay for one board session")
    cli.add_argument("--host", default="192.168.2.1")
    cli.add_argument("--port", type=int, default=48232)
    args = cli.parse_args()
    if not (FOLDER / "key").exists():
        FOLDER.mkdir(parents=True, exist_ok=True)
        (FOLDER / "key").write_text(secrets.token_hex(32), encoding="ascii")
    serve(args.port, args.host)
