"""Compare upstream dataset metadata with pinned and independently audited data."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import subprocess
from uuid import uuid4

from audit_b4 import read_stable


def digest(data):
    return hashlib.sha256(data).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("hardware", type=Path)
    parser.add_argument("archive_receipt", type=Path)
    parser.add_argument("split_receipt", type=Path)
    parser.add_argument("content_receipt", type=Path)
    args = parser.parse_args()
    manifests = args.hardware / "v2/models/manifests"
    speech_path = "v2/models/manifests/speech_kws10.json"
    commit = "120ffe9a58783030d113740dbda75b5306bb59be"
    frozen = subprocess.check_output(["git", "-C", str(args.hardware), "show", f"{commit}:{speech_path}"])
    speech_bytes = read_stable(manifests / "speech_kws10.json")
    paderborn_bytes = read_stable(manifests / "paderborn_pu3.json")
    speech_same = json.loads(frozen) == json.loads(speech_bytes)
    if not speech_same:
        raise ValueError("working speech manifest changed in content")
    candidate = json.loads(paderborn_bytes)
    archive = json.loads(args.archive_receipt.read_bytes())
    split = json.loads(args.split_receipt.read_bytes())
    content_bytes = args.content_receipt.read_bytes()
    content = json.loads(content_bytes)
    if archive["exit"] or split["exit"] or candidate["split"] != split["split"]:
        raise ValueError("candidate or evidence has a different bearing split")
    by_bearing = {name: key for key, groups in split["split"].items() for name in groups}
    labels = {"healthy": "healthy", "outer_race_damage": "outer_race", "inner_race_damage": "inner_race"}
    if candidate["bearings"].keys() != archive["archives"].keys():
        raise ValueError("candidate or evidence has a different archive roster")
    for bearing, item in archive["archives"].items():
        conditions = sorted({"_".join(Path(name).stem.split("_")[:3]) for name in item["members"]})
        expected = {"split": by_bearing[bearing], "label": labels[item["class"]], "archive": item["file"],
                    "archive_sha256": item["sha256"], "n_files": len(item["members"]),
                    "conditions": conditions}
        if candidate["bearings"][bearing] != expected:
            raise ValueError(f"candidate metadata differs from independent evidence: {bearing}")
    loader_path = args.hardware / "v2/models/paderborn/data.py"
    loader = read_stable(loader_path)
    [(lower, upper)] = re.findall(rb"not\s+(\d+)\s*<=\s*len\(x\)\s*<=\s*(\d+)", loader)
    lower, upper = int(lower), int(upper)
    if not 0 < lower <= upper or content["exit"] or digest(content_bytes) != split["content_receipt_sha256"]:
        raise ValueError("invalid waveform evidence or loader length bounds")
    outside = sorted(path for path, record in content["recordings"].items()
                     if not lower <= record["samples"] <= upper)
    model_metadata = {}
    for path in sorted(loader_path.parent.rglob("model*.json")):
        raw = read_stable(path)
        model = json.loads(raw)
        train_groups = model["training"]["train_groups"]
        if sorted(train_groups) != sorted(split["split"]["train"]):
            raise ValueError(f"candidate training group metadata differs: {path.name}")
        model_metadata[path.relative_to(args.hardware).as_posix()] = {
            "sha256": digest(raw), "train_groups": train_groups,
        }
    run_id = datetime.now(timezone.utc).strftime("k2-data-handoff-%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    folder = Path(__file__).resolve().parents[2] / "evidence" / run_id
    folder.mkdir()
    snapshots = {"speech-working.json": speech_bytes, "paderborn-working.json": paderborn_bytes}
    for name, raw in snapshots.items():
        (folder / name).write_bytes(raw)
    result = {"run_id": run_id, "exit": 0, "scope": "Working manifests compared. No freeze adoption.",
              "speech_same_semantics": speech_same, "speech_matches_frozen_git_bytes": speech_bytes == frozen,
              "speech_freeze_commit": commit, "speech_frozen_git_sha256": digest(frozen),
              "paderborn_bearings_verified": len(by_bearing),
              "paderborn_recordings_indexed": sum(item["n_files"] for item in candidate["bearings"].values()),
              "paderborn_loader_sha256": digest(loader), "paderborn_loader_bounds": [lower, upper],
              "paderborn_length_rejections": outside,
              "paderborn_working_model_metadata": model_metadata,
              "archive_receipt_sha256": digest(args.archive_receipt.read_bytes()),
              "split_receipt_sha256": digest(args.split_receipt.read_bytes()),
              "files_sha256": {name: digest(raw) for name, raw in snapshots.items()}}
    (folder / "receipt.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
