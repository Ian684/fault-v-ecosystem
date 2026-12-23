# Board side of tests/board_relay.py (Python 3.6). Usage: python3 agent.py RELAY KEY_FILE [FIRST_JOB]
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
