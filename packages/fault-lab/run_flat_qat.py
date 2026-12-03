"""Run the registered flat QAT fine-tune using pinned upstream training code."""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import subprocess
import sys
from uuid import uuid4

from data_intake import sha


FREEZE = "120ffe9a58783030d113740dbda75b5306bb59be"
BASE = "v2/models/speech_pilot/kws10_c/model_flat_s1"
FILES = (
    "v2/models/cwru_pilot/train.py", "v2/models/cwru_pilot/data.py",
    "v2/models/speech_pilot/data.py", f"{BASE}.json", f"{BASE}_fp32.pt",
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("hardware", type=Path)
    parser.add_argument("dataset", type=Path)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[2]
    stamp = datetime.now(timezone.utc).strftime("k2-flat-qat-%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    evidence = root / "evidence" / stamp
    evidence.mkdir()
    staging = root / ".tooling" / stamp
    original = {}
    for path in FILES:
        destination = staging / path
        destination.parent.mkdir(parents=True, exist_ok=True)
        raw = subprocess.check_output(["git", "-C", str(args.hardware), "show", f"{FREEZE}:{path}"])
        destination.write_bytes(raw)
        original[path] = sha(destination)
    output = evidence / "flat_qat_s1.json"
    guard = Path(__file__).with_name("speech_tune_guard.py")
    arguments = [
        "--out", str(output), "--dataset", "speech", "--classset", "kws10", "--arch", "speech_c",
        "--head", "flat", "--seed", "1", "--epochs", "0", "--qat-epochs", "6",
        "--cap-per-class", "2000", "--input-pct", "99.9", "--aug-shift", "0",
        "--init-from", str(staging / f"{BASE}_fp32.pt"),
    ]
    env = {**os.environ, "OMP_NUM_THREADS": "4", "MKL_NUM_THREADS": "4"}
    launcher = [sys.executable, "-B", str(guard), str(args.dataset.resolve()),
                str(staging / FILES[0]), *arguments]
    print(f"{stamp}: running guarded trainer, see train.stdout", flush=True)
    with (evidence / "train.stdout").open("wb") as stdout, (evidence / "train.stderr").open("wb") as stderr:
        code = subprocess.run(launcher, cwd=staging, env=env, stdout=stdout, stderr=stderr).returncode
    report = {"run_id": stamp, "exit": code, "scope": "Exploratory train/tune QAT only.",
              "freeze_commit": FREEZE, "upstream_artifacts_sha256": original,
              "guard_sha256": sha(guard), "arguments": arguments,
              "files_sha256": {path.name: sha(path) for path in evidence.iterdir() if path.is_file()}}
    (evidence / "receipt.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n")
    return code


if __name__ == "__main__":
    raise SystemExit(main())
