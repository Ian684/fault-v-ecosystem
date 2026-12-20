# Board side of tests/board_relay.py (Python 3.6). Usage: python3 agent.py RELAY KEY [FIRST_JOB]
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
