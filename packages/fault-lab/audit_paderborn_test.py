"""Recompute Paderborn metrics from evaluation outputs, without reading test audio."""
import argparse
from collections import Counter
from datetime import datetime, timezone
from fractions import Fraction
import hashlib
import json
from pathlib import Path
import subprocess
from uuid import uuid4

import numpy as np

from audit_b4 import read_stable


def sha(data):
    return hashlib.sha256(data).hexdigest()


def verify(result, names, counts, cohort, frozen_hashes):
    groups = result["groups"]
    if (groups != sorted(counts) or result["freeze_manifest_sha256"] not in frozen_hashes
            or result["windows"] != sum(counts.values())
            or result["bootstrap"] != {"draws": 2000, "seed": 20261203, "unit": "bearing"}):
        raise ValueError("Paderborn test cohort or freeze mismatch")
    matrix = result["confusion_matrix"]
    if (len(matrix) != len(names) or any(len(row) != len(names) for row in matrix)
            or any(type(n) is not int or n < 0 for row in matrix for n in row)):
        raise ValueError("invalid Paderborn confusion matrix")
    if [sum(row) for row in matrix] != [cohort[name] for name in names]:
        raise ValueError("Paderborn confusion matrix support differs from archive metadata")
    diagonal = [matrix[i][i] for i in range(len(names))]
    denominators = [sum(row) + sum(col) for row, col in zip(matrix, zip(*matrix))]
    total = sum(counts.values())
    correct = sum(diagonal)
    accuracy = Fraction(correct, total)
    f1 = sum(Fraction(2 * hits, den) for hits, den in zip(diagonal, denominators)) / len(names)
    fp32 = Fraction(round(result["fp32_acc"] * total), total)
    per_group = result["per_group_int8_acc"]
    if set(per_group) != set(counts):
        raise ValueError("unexpected bearing metrics")
    group_hits = {}
    for bearing, acc in per_group.items():
        hits = round(acc * counts[bearing])
        if not 0 <= hits <= counts[bearing] or abs(acc - hits / counts[bearing]) > 1e-12:
            raise ValueError(f"invalid per-bearing accuracy: {bearing}")
        group_hits[bearing] = hits
    if sum(group_hits.values()) != correct:
        raise ValueError("per-bearing correct counts disagree with the confusion matrix")
    for key, value in (("int8_acc", accuracy), ("int8_macro_f1", f1), ("fp32_acc", fp32),
                       ("int8_minus_fp32_pp", 100 * (accuracy - fp32))):
        if abs(result[key] - float(value)) > 1e-12:
            raise ValueError(f"inconsistent Paderborn metric: {key}")
    rng = np.random.default_rng(20261203)
    picked = rng.integers(0, len(groups), size=(2000, len(groups)))
    draws = np.array([group_hits[bearing] for bearing in groups])[picked].sum(1)
    support = np.array([counts[bearing] for bearing in groups])[picked].sum(1)
    interval = np.percentile(draws / support, [2.5, 97.5]).tolist()
    if any(abs(a - b) > 1e-12 for a, b in zip(interval, result["int8_acc_ci95_bearing_bootstrap"], strict=True)):
        raise ValueError("bearing-block confidence interval differs")
    return {"windows": total, "int8_correct": correct, "int8_accuracy": float(accuracy),
            "int8_macro_f1": float(f1), "fp32_accuracy": float(fp32),
            "int8_minus_fp32_pp": float(100 * (accuracy - fp32)), "bearing_ci95": interval}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("hardware", type=Path)
    parser.add_argument("freeze_receipt", type=Path)
    parser.add_argument("content_receipt", type=Path)
    parser.add_argument("--commit", help="commit containing the completed upstream results")
    parser.add_argument("--working-partial", action="store_true", help="record worktree results as provisional")
    args = parser.parse_args()
    if bool(args.commit) == args.working_partial:
        parser.error("supply one of --commit or --working-partial")
    freeze_raw = args.freeze_receipt.read_bytes()
    frozen = json.loads(freeze_raw)
    content = json.loads(args.content_receipt.read_bytes())
    manifest = args.freeze_receipt.with_name("upstream-freeze.json").read_bytes()
    if frozen["exit"] or content["exit"] or sha(manifest) != frozen["files_sha256"]["upstream-freeze.json"]:
        raise ValueError("inconsistent Paderborn evidence")
    candidates = json.loads(manifest)["models"]
    freeze_hashes = {sha(manifest), sha(manifest.replace(b"\n", b"\r\n"))}
    workload = frozen["secondary_workload"]
    hop, window = workload["eval_hop_samples"], workload["window_samples"]
    counts, class_counts = Counter(), Counter()
    names = ["healthy", "outer_race", "inner_race"]
    for member, info in content["recordings"].items():
        bearing = member.split("/")[0]
        if bearing in frozen["split"]["test"]:
            length = (info["samples"] + 3) // 4
            windows = len(range(window - 1 + hop, length, hop))
            counts[bearing] += windows
            class_counts[{"K0": names[0], "KA": names[1], "KI": names[2]}[bearing[:2]]] += windows

    def git(*options):
        return subprocess.check_output(["git", "-C", str(args.hardware), *options])

    commit = None
    if args.commit:
        commit = git("rev-parse", "--verify", f"{args.commit}^{{commit}}").decode("ascii").strip()
        git("merge-base", "--is-ancestor", frozen["freeze_commit"], commit)
    results, sources = {}, {}
    for key, model in candidates.items():
        name = f"v2/evidence/g1/test_once_pu/{key}.json"
        if commit:
            raw = git("show", f"{commit}:{name}")
        else:
            path = args.hardware / name
            if not path.is_file():
                continue
            raw = read_stable(path)
        item = json.loads(raw)
        if item["model"] != model["model"]:
            raise ValueError(f"unexpected Paderborn model: {key}")
        results[key] = verify(item, names, counts, class_counts, freeze_hashes)
        sources[f"{key}.json"] = raw
    if not results:
        raise ValueError("no results to audit")
    stamp = datetime.now(timezone.utc).strftime("k2-paderborn-test-audit-%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    out = Path(__file__).resolve().parents[2] / "evidence" / stamp
    out.mkdir()
    for name, data in sources.items():
        (out / name).write_bytes(data)
    report = {"run_id": stamp, "exit": 0, "result_commit": commit, "provisional": not bool(commit),
              "scope": "Source-count and bearing-block metric audit. No inference.",
              "freeze_receipt_sha256": sha(freeze_raw), "files_sha256": {k: sha(v) for k, v in sources.items()},
              "bearing_window_counts": counts, "results": results}
    (out / "receipt.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
