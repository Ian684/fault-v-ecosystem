"""Real-board check of the relay's result-delivery retry (ADR 0044, fix d7129fb).

Run on the host during a relay session, after the board work, with FV_BOARD_RELAY and FV_BOARD_RELAY_DIR set and
the agent running. It makes the host unable to store a result for a while by putting a directory where the server
writes its staging file, so the board agent's PUT fails:

1. retry: the obstacle is removed about 1.2 s after the job's command finished; the agent must deliver the same
   result on a later attempt, and the command must have run exactly once (it appends one line to a board file).
2. give-up: the obstacle stays; the agent must stop with exit code 3 after five attempts, and the host times out.
   The agent then has to be restarted by the operator with the next job number, which this script prints.

Writes a JSON receipt to the folder given by --out. Uses the relay only; no SSH.
"""
import argparse
import hashlib
import json
import os
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import board_relay  # noqa: E402

COUNT = "/root/fv2_install/retry_count"


def _next():
    counter = board_relay.FOLDER / "seq"
    return int(counter.read_text()) + 1 if counter.exists() else 1


def _block(number):
    obstacle = board_relay.FOLDER / "inbox" / f"out-{number}.json.part"
    obstacle.mkdir()
    return obstacle


def retry_case():
    number = _next()
    obstacle = _block(number)
    mark = board_relay.FOLDER / "inbox" / f"mark-{number}.json"
    cmd = (f"echo run >> {COUNT} && curl -sf -X PUT --data-binary '' {board_relay.RELAY}/mark-{number}.json && "
           f"wc -l < {COUNT}")
    removed = {}

    def unblock():
        limit = time.monotonic() + 90
        while not mark.exists():
            if time.monotonic() > limit:
                obstacle.rmdir()
                return
            time.sleep(0.05)
        time.sleep(1.2)
        obstacle.rmdir()
        removed["at"] = time.monotonic()

    worker = threading.Thread(target=unblock, daemon=True)
    worker.start()
    start = time.monotonic()
    code, out, err = board_relay.remote(cmd, timeout=60)
    took = time.monotonic() - start
    worker.join(5)
    code2, count, _ = board_relay.remote(f"wc -l < {COUNT}", timeout=30)
    ok = "at" in removed and code == 0 and code2 == 0 and count.strip() == "1" and out.strip() == "1" and "at" in removed
    return {"job": number, "code": code, "out": out, "err": err, "runs_on_board": count.strip(),
            "seconds": round(took, 2), "verdict": "PASS" if ok else "FAIL"}


def give_up_case():
    number = _next()
    obstacle = _block(number)
    try:
        board_relay.remote(f"echo run >> {COUNT}", timeout=5)
        outcome = "answered"
    except TimeoutError:
        outcome = "timeout"
    finally:
        obstacle.rmdir()
    return {"job": number, "host_outcome": outcome, "restart_agent_with_n": number + 1,
            "verdict": "PENDING_BOARD_LOG" if outcome == "timeout" else "FAIL"}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("case", choices=["retry", "give-up"])
    cli.add_argument("--out", required=True, type=Path)
    args = cli.parse_args()
    if not board_relay.enabled():
        sys.exit("set FV_BOARD_RELAY and FV_BOARD_RELAY_DIR")
    agent = (board_relay.FOLDER / "serve" / "agent.py").read_bytes()
    result = retry_case() if args.case == "retry" else give_up_case()
    receipt = {"case": args.case, "utc": datetime.now(timezone.utc).isoformat(),
               "agent_sha256": hashlib.sha256(agent).hexdigest(), **result}
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / f"{args.case}.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(receipt, indent=2))
    return 0 if receipt["verdict"] in {"PASS", "PENDING_BOARD_LOG"} else 1


if __name__ == "__main__":
    sys.exit(main())
