"""Check the upstream bearing assignment against the independent recording audit."""
import argparse
import ast
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import subprocess
from uuid import uuid4

from data_intake import sha
from paderborn_intake import BEARINGS


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("hardware", type=Path)
    parser.add_argument("commit")
    parser.add_argument("content_receipt", type=Path)
    args = parser.parse_args()
    commit = subprocess.check_output(
        ["git", "-C", str(args.hardware), "rev-parse", "--verify", f"{args.commit}^{{commit}}"],
        text=True,
    ).strip()
    code = subprocess.check_output(
        ["git", "-C", str(args.hardware), "show", f"{commit}:v2/models/paderborn/data.py"]
    )
    module = ast.parse(code)
    assignment = next(item.value for item in module.body if isinstance(item, ast.Assign) and
                      any(isinstance(target, ast.Name) and target.id == "SPLIT" for target in item.targets))
    splits = ast.literal_eval(assignment)
    bearing_labels = {bearing: label for label, bearings in BEARINGS.items() for bearing in bearings}
    counts = Counter(bearing for groups in splits.values() for bearing in groups)
    if set(splits) != {"train", "tune", "test"} or counts != dict.fromkeys(bearing_labels, 1):
        raise ValueError("bearing split has overlap, missing groups or unknown groups")
    bearing_split = {bearing: split for split, bearings in splits.items() for bearing in bearings}
    source = json.loads(args.content_receipt.read_bytes())
    clip_counts = Counter()
    class_counts = {split: Counter() for split in splits}
    for split, groups in splits.items():
        class_counts[split].update(bearing_labels[group] for group in groups)
        if set(class_counts[split]) != set(BEARINGS):
            raise ValueError(f"{split} has missing classes")
    out_of_range = {split: [] for split in splits}
    for member, record in source["recordings"].items():
        bearing = member.split("/", 1)[0]
        split = bearing_split[bearing]
        clip_counts[split] += 1
        # These are the inclusive guards in the pinned upstream load_file().
        if not 250000 <= record["samples"] <= 270000:
            out_of_range[split].append(
                {"member": member, "samples": record["samples"], "average_hz": record["average_hz"]}
            )
    if source["exit"] or sum(clip_counts.values()) != source["recordings_checked"]:
        raise ValueError("incomplete independent content receipt")
    run_id = datetime.now(timezone.utc).strftime("k2-paderborn-split-%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    folder = Path(__file__).resolve().parents[2] / "evidence" / run_id
    folder.mkdir()
    result = {"run_id": run_id, "exit": 0, "commit": commit, "split": splits,
              "scope": "Bearing split and input guard compatibility audit. No training or evaluation.",
              "content_receipt_sha256": sha(args.content_receipt),
              "upstream_data_sha256": hashlib.sha256(code).hexdigest(),
              "recordings_by_split": clip_counts, "bearings_by_class_and_split": class_counts,
              "upstream_length_guard": [250000, 270000], "excluded_by_length_guard": out_of_range}
    (folder / "receipt.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps({"run_id": run_id, "recordings_by_split": clip_counts,
                      "excluded_by_length_guard": {split: len(items) for split, items in out_of_range.items()}}))


if __name__ == "__main__":
    main()
