"""Verify the secondary G1 freeze against Git and the independent data audit."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from math import prod
from pathlib import Path, PurePosixPath
import re
import subprocess
from uuid import uuid4

from verify_speech_freeze import match_git_bytes


BASE = "models/manifests/paderborn_pu3.json"
FREEZE = "models/manifests/freeze_g1_pu.json"


def digest(data):
    return hashlib.sha256(data).hexdigest()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("hardware", type=Path)
    p.add_argument("commit")
    p.add_argument("data_audit", type=Path)
    args = p.parse_args()
    receipt_raw = args.data_audit.read_bytes()
    source = json.loads(receipt_raw)
    candidate = args.data_audit.with_name("paderborn-working.json").read_bytes()
    if (source["exit"] or source["paderborn_length_rejections"]
            or digest(candidate) != source["files_sha256"]["paderborn-working.json"]):
        raise ValueError("failed or inconsistent independent data audit")

    def git(*options):
        return subprocess.check_output(["git", "-C", str(args.hardware), *options])

    commit = git("rev-parse", "--verify", f"{args.commit}^{{commit}}").decode("ascii").strip()

    def blob(path):
        if (not re.fullmatch(r"[A-Za-z0-9_./-]+", path)
                or PurePosixPath(path).is_absolute() or ".." in PurePosixPath(path).parts):
            raise ValueError(f"unsupported Paderborn freeze path: {path}")
        return git("show", f"{commit}:v2/{path}")

    raw = blob(FREEZE)
    freeze = json.loads(raw)
    ancestor = freeze["git_head"]
    if not re.fullmatch(r"[0-9a-f]{40}", ancestor):
        raise ValueError("invalid pre-freeze commit")
    git("merge-base", "--is-ancestor", ancestor, commit)
    pins = dict(freeze["code"])
    data = json.loads(blob(BASE))
    if BASE not in pins or data != json.loads(candidate):
        raise ValueError("frozen dataset differs from independently audited metadata")
    train_groups = sorted(data["split"]["train"])
    workload = freeze["secondary_workload"]
    models = {}
    for key, item in freeze["models"].items():
        for kind in ("model", "fp32"):
            path = item[kind]
            if path in pins:
                raise ValueError(f"duplicate frozen path: {path}")
            pins[path] = item[f"{kind}_sha256"]
        model = json.loads(blob(item["model"]))
        arch = model["arch"]
        training = model["training"]
        stride = prod(layer["s"] for layer in arch["convs"])
        if (arch["dataset"] != "paderborn" or arch["head"] != item["head"]
                or training["seed"] != item["seed"] or sorted(training["train_groups"]) != train_groups
                or arch["window"] != workload["window_samples"]
                or any(not 0 < hop <= arch["window"] or hop % stride
                       for hop in [workload["eval_hop_samples"], *workload["hop_sweep"]])):
            raise ValueError(f"frozen model metadata does not match its workload: {key}")
        models[key] = {"head": item["head"], "seed": item["seed"], "total_stride": stride,
                       "training_bearings_reported": train_groups}
    verified = {path: match_git_bytes(path, blob(path), expected) for path, expected in pins.items()}
    run_id = datetime.now(timezone.utc).strftime("k2-paderborn-freeze-%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    folder = Path(__file__).resolve().parents[2] / "evidence" / run_id
    folder.mkdir()
    (folder / "upstream-freeze.json").write_bytes(raw)
    report = {"run_id": run_id, "exit": 0, "scope": "Frozen artifact identity and metadata. No inference.",
              "freeze_commit": commit, "pre_freeze_commit": ancestor, "data_audit_receipt_sha256": digest(receipt_raw),
              "files_sha256": {"upstream-freeze.json": digest(raw)}, "verified_committed_files": verified,
              "split": data["split"], "models": models, "secondary_workload": workload}
    (folder / "receipt.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps({"run_id": run_id, "freeze_commit": commit, "artifacts": len(verified),
                      "models": list(models), "bearing_counts": data["counts"]}))


if __name__ == "__main__":
    main()
