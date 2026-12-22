"""Rehearse a whole relay session (ADR 0044) with WSL in the board's place, from the typed line to the clean-up.

The host side is the real one: tests/board_relay.py serving in its own process. The start line goes into an
interactive bash as the owner would type it, only with a temporary folder instead of /root/fv2_install. This checks the
relay on a real Linux system over a real network link. It does not check the board: Python 3.6, the PYNQ image, the
root shell in Jupyter and the FPGA are not involved.
"""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import sys
import tempfile
import time
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]


def wsl(distro, user, script, *, interactive=False, timeout=60):
    shell = ["bash", "-i"] if interactive else ["bash", "-s"]
    return subprocess.run(["wsl", "-d", distro, "-u", user, "--exec", *shell], input=script.encode(),
                          capture_output=True, timeout=timeout)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--distro", default="Ubuntu-D")
    cli.add_argument("--user", default="anton")
    args = cli.parse_args()
    linux = lambda script, **options: wsl(args.distro, args.user, script, **options)
    host = re.search(r"via (\S+)", linux("ip route show default").stdout.decode())[1]
    with socket.socket() as probe:
        probe.bind((host, 0))
        port = probe.getsockname()[1]
    os.environ["FV_BOARD_RELAY"] = f"http://{host}:{port}"
    local = tempfile.TemporaryDirectory(prefix="fv-relay-")
    os.environ["FV_BOARD_RELAY_DIR"] = local.name
    sys.path.insert(0, str(ROOT / "tests"))
    import board_relay as relay
    run = datetime.now(timezone.utc).strftime("k5-relay-linux-rehearsal-%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    evidence = ROOT / "evidence" / run
    evidence.mkdir()
    checks, notes = {}, {}
    board = linux("mktemp -d /tmp/fv-board-XXXXXX").stdout.decode().strip()
    server = subprocess.Popen([sys.executable, "-B", str(ROOT / "tests/board_relay.py"), "--host", host,
                               "--port", str(port)], stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    error = None

    def check(name, ok, note=None):
        checks[name] = bool(ok)
        if note is not None:
            notes[name] = note
        print("PASS" if ok else "FAIL", name, "" if note is None else note, flush=True)

    def start(first=1):
        return linux(relay.bootstrap_command(board, first) + "\nsleep 1\nhistory\nexit\n", interactive=True)

    def processes():
        return linux(f"pgrep -af '[a]gent.py http://{host}:{port}'").stdout.decode()

    try:
        ready = time.monotonic() + 15
        while not (Path(local.name) / "serve/agent.py").is_file() or not (Path(local.name) / "key").is_file():
            if server.poll() is not None or time.monotonic() > ready:
                raise RuntimeError("the relay did not start")
            time.sleep(0.1)
        reach = linux(f"curl -s -m 5 -o /dev/null -w '%{{http_code}}' http://{host}:{port}/agent.py").stdout.decode()
        if reach != "200":
            raise RuntimeError(f"WSL cannot reach the relay on {host} (curl {reach}); a firewall may block it")
        key = (Path(local.name) / "key").read_text(encoding="ascii")

        served = Path(local.name) / "serve/agent.py"
        genuine = served.read_bytes()
        served.write_bytes(genuine + b"# changed\n")
        start()
        check("a changed agent is not started", not processes())
        served.write_bytes(genuine)

        shell = start()
        running = processes()
        check("the typed line starts the agent and it outlives the shell", running.count("agent.py") == 1)
        check("the key is not in the process list, the shell history or the folder",
              key not in running and key not in shell.stdout.decode("utf-8", "replace").split("history\n")[-1]
              and key not in linux(f"cat {board}/*").stdout.decode("utf-8", "replace"))
        linux_name = relay.remote("cat /etc/os-release | grep PRETTY; python3 --version; id -un")
        check("a job runs", linux_name[0] == 0, linux_name[1].split("\n")[:3])
        answer = relay.remote("echo 正常; echo 錯誤 >&2; exit 7")
        check("exit code, output and error text come back", answer == (7, "正常\n", "錯誤\n"))
        check("a job over its time limit is stopped", relay.remote("sleep 30", timeout=2)[0] == 124)

        with tempfile.TemporaryDirectory() as folder:
            blob = Path(folder) / "bitstream with space.bin"
            blob.write_bytes(os.urandom(4 * 1024 * 1024))
            digest = hashlib.sha256(blob.read_bytes()).hexdigest()
            relay.upload([blob], board)
            told = relay.remote(f"sha256sum '{board}/{blob.name}'")[1].split()[0]
            check("a 4 MB file arrives intact", told == digest)
            bad = relay.remote(f"cd {board} && curl -sf -o x {relay.RELAY}/blob-{digest} && printf x >> x && "
                               f"echo '{digest}  x' | sha256sum -c --quiet")
            check("a damaged file is refused", bad[0] != 0)
            name = f"back-{uuid4().hex[:8]}.bin"
            put = f"curl -s -o /dev/null -w '%{{http_code}}' -T '{board}/{blob.name}' {relay.RELAY}/{name}"
            codes = relay.remote(f"{put}; echo; {put}")[1].split()
            check("a result file comes back once and cannot be replaced", codes == ["201", "409"]
                  and hashlib.sha256((Path(local.name) / "inbox" / name).read_bytes()).hexdigest() == digest)

        for case in ("retry", "give-up"):
            done = subprocess.run([sys.executable, "-B", str(ROOT / "tests/board_relay_retry_check.py"), case,
                                   "--board-folder", board, "--out", str(evidence)], capture_output=True, timeout=150)
            report = json.loads((evidence / f"{case}.json").read_bytes())
            check(f"delivery {case}", done.returncode == 0, report["verdict"])
        log = linux(f"cat {board}/agent.log").stdout.decode()
        check("after five failed deliveries the agent stops and says so",
              not processes() and "after 5 attempts" in log)
        again = report["restart_agent_with_n"]
        start(first=again)
        check("it continues with the next job after a restart", relay.remote("echo back")[:2] == (0, "back\n"), again)
        check("the end job stops the agent", relay.remote("__exit__")[1] == "bye")
        time.sleep(1)
        check("no agent is left running", not processes())
        (evidence / "agent.log").write_text(linux(f"cat {board}/agent.log").stdout.decode(), encoding="utf-8",
                                            newline="\n")
    except Exception as exc:
        error = f"{type(exc).__name__}: {exc}"
        print(error)
    finally:
        linux(f"pkill -f '[a]gent.py http://{host}:{port}'; rm -rf {board}")
        server.terminate()
        server.wait(10)
        local.cleanup()
    passed = error is None and all(checks.values())
    receipt = {"run_id": run, "exit": int(not passed), "evidence_level": "HOST",
               "scope": "relay session on Windows and WSL Linux; not a board run", "error": error,
               "agent_sha256": hashlib.sha256(relay.AGENT.encode()).hexdigest(), "checks": checks, "notes": notes,
               "source_sha256": {name: hashlib.sha256((ROOT / "tests" / name).read_bytes()).hexdigest() for name in
                                 ("board_relay.py", "board_relay_retry_check.py", "rehearse_board_relay.py")},
               "files_sha256": {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(evidence.iterdir())}}
    (evidence / "receipt.json").write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + "\n", encoding="utf-8",
                                           newline="\n")
    print(run, "PASS" if passed else "FAIL")
    return receipt["exit"]


if __name__ == "__main__":
    sys.exit(main())
