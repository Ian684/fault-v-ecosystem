"""Compare the newly committed B3 dense summaries with earlier local RTL repeats."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from fv import ROOT, hardware_blob, sha
from audit_b3 import audit

COMMIT = "788d5617d3a6107545e23705ba46391ffbecb407"
RUNS = {"flat": "k5-b3-dense-20261204T112731Z-102ff72c", "gap": "k5-b3-dense-20261204T112731Z-53b79740"}
FIELDS = ("mode", "model", "windows", "hop", "halt_cause", "status", "total_cycles", "retired", "per_window_cycles",
          "steady_median_cycles", "class_agreement", "expected", "got", "verdict")


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--hardware", type=Path, required=True)
    args = cli.parse_args()
    ident = datetime.now(timezone.utc).strftime("k5-g3-dense-match-%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    output = ROOT / "evidence" / ident
    output.mkdir()
    results = {}
    for model, run in RUNS.items():
        path = f"v2/evidence/g3/b3/{model}_result_fv2_fw_b1_plain_MODE_DENSE.json"
        source = hardware_blob(args.hardware, COMMIT, path)
        (output / f"{model}-upstream.json").write_bytes(source)
        latest = json.loads(source)
        prior = ROOT / "evidence" / run
        receipt = json.loads((prior / "receipt.json").read_bytes())
        repeats = (prior / "repeat-summary.json").read_bytes()
        trace = (prior / "xsim.stdout").read_bytes()
        if (receipt["exit"] or sha(repeats) != receipt["files_sha256"]["repeat-summary.json"]
                or sha(trace) != receipt["files_sha256"]["xsim.stdout"]):
            raise ValueError(f"local dense repeat is missing or fails integrity: {model}")
        old = json.loads(repeats)
        fields = [key for key in FIELDS if latest[key] != old[key]]
        if fields:
            raise ValueError(f"new upstream dense summary differs for {model}: {fields}")
        observation = audit(trace, latest)
        if observation["verdict"] != "PASS" or observation["completed_windows"] != 16:
            raise ValueError(f"local trace cannot independently confirm the fixed record: {model}")
        results[model] = {"independent_rtl_run": run, "source_sha256": sha(source), **observation}
    record = {"run_id": ident, "exit": 0, "hardware_commit": COMMIT, "evidence_level": "SIM",
              "scope": "Upstream compressed summaries compared to the earlier isolated local simulations",
              "results": results, "files_sha256": {path.name: sha(path.read_bytes()) for path in output.iterdir()}}
    (output / "receipt.json").write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(ident)


if __name__ == "__main__":
    main()
