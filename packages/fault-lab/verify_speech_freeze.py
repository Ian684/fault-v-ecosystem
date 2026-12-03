"""Verify the upstream speech freeze against committed bytes and split metadata."""
import argparse
from collections import Counter
from datetime import datetime, timezone
import hashlib
from itertools import combinations
import json
from pathlib import Path, PurePosixPath
import re
import subprocess
from uuid import uuid4

from data_intake import sha


MANIFEST = "models/manifests/freeze_g1.json"
DATA_MANIFEST = "models/manifests/speech_kws10.json"

def match_git_bytes(path, content, digest):
    git_digest = hashlib.sha256(content).hexdigest()
    mode = "identical"
    if git_digest != digest:
        is_text = PurePosixPath(path).suffix in {".c", ".h", ".json", ".md", ".py"}
        if (not is_text or b"\r" in content
                or hashlib.sha256(content.replace(b"\n", b"\r\n")).hexdigest() != digest):
            raise ValueError(f"committed {path} differs from the freeze")
        mode = "Windows CRLF of committed text"
    return {"manifest_sha256": digest, "git_sha256": git_digest, "match": mode}


def verify_split(dataset, expected):
    root = dataset / "extract"
    if sha(dataset / "speech_commands_v0.02.tar.gz") != expected["archive_sha256"]:
        raise ValueError("Speech Commands archive digest differs from the freeze")
    official = {}
    for split in ("validation", "testing"):
        path = root / f"{split}_list.txt"
        if sha(path) != expected["list_sha256"][split]:
            raise ValueError(f"{split} list digest differs from the freeze")
        lines = path.read_text(encoding="ascii").splitlines()
        if len(lines) != len(set(lines)):
            raise ValueError(f"{split} list contains duplicate clips")
        official[split] = set(lines)
    if official["validation"] & official["testing"]:
        raise ValueError("official validation and testing lists share clips")
    classes = expected["per_class"]["train"].keys()
    groups = {split: set() for split in ("train", "tune", "test")}
    counts = {split: Counter() for split in groups}
    known = set()
    for label in classes:
        if not re.fullmatch(r"[a-z]+", label):
            raise ValueError(f"invalid class label: {label}")
        for path in (root / label).glob("*.wav"):
            match = re.fullmatch(r"([0-9a-f]+)_nohash_\d+\.wav", path.name)
            if not match:
                raise ValueError(f"invalid recording name: {path}")
            relative = f"{label}/{path.name}"
            known.add(relative)
            split = "train"
            if relative in official["validation"]:
                split = "tune"
            elif relative in official["testing"]:
                split = "test"
            groups[split].add(match[1])
            counts[split][label] += 1
    missing = {name for names in official.values() for name in names
               if name.split("/")[0] in classes and name not in known}
    if missing:
        raise ValueError(f"{len(missing)} listed clips are missing")
    clips = {split: sum(count.values()) for split, count in counts.items()}
    speakers = {split: len(group) for split, group in groups.items()}
    overlap = {f"{a}-{b}": len(groups[a] & groups[b]) for a, b in combinations(groups, 2)}
    if (clips != expected["clips"] or speakers != expected["speakers"] or
            counts != expected["per_class"] or overlap != expected["speaker_overlap"] or
            any(overlap.values())):
        raise ValueError("split counts, label support or speaker overlap differ from the freeze")
    return {"clips": clips, "speakers": speakers, "per_class": counts, "speaker_overlap": overlap}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("hardware", type=Path)
    parser.add_argument("commit", help="full commit containing the G1 freeze")
    parser.add_argument("dataset", type=Path)
    args = parser.parse_args()
    if not re.fullmatch(r"[0-9a-f]{40}", args.commit):
        parser.error("expected a full Git commit hash")

    def git(*options):
        return subprocess.check_output(["git", "-C", str(args.hardware), *options])

    def blob(path):
        if not re.fullmatch(r"[A-Za-z0-9_./-]+", path) or Path(path).is_absolute() or ".." in PurePosixPath(path).parts:
            raise ValueError(f"unsupported manifest path: {path}")
        return git("show", f"{args.commit}:v2/{path}")

    raw = blob(MANIFEST)
    manifest = json.loads(raw)
    ancestor = manifest["git_head"]
    if not re.fullmatch(r"[0-9a-f]{40}", ancestor):
        raise ValueError("invalid pre-freeze hardware commit identity")
    git("merge-base", "--is-ancestor", ancestor, args.commit)
    artifacts = dict(manifest["code"])
    for model in manifest["models"].values():
        for kind in ("model", "fp32"):
            path, digest = model[kind], model[f"{kind}_sha256"]
            if path in artifacts:
                raise ValueError(f"unexpected repeated file in the freeze: {path}")
            artifacts[path] = digest
    if DATA_MANIFEST not in artifacts:
        raise ValueError("G1 freeze does not pin the speech data manifest")
    verified = {path: match_git_bytes(path, blob(path), digest) for path, digest in artifacts.items()}
    split = verify_split(args.dataset, json.loads(blob(DATA_MANIFEST)))
    workload = manifest["primary_workload"]
    if (workload["hop_samples"] * 1000 != workload["sample_rate_hz"] * workload["hop_ms"]
            or workload["hop_samples"] not in workload["hop_sweep"]):
        raise ValueError("inconsistent hop size, time or sweep")
    run_id = datetime.now(timezone.utc).strftime("k2-speech-freeze-%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    evidence = Path(__file__).resolve().parents[2] / "evidence" / run_id
    evidence.mkdir()
    (evidence / "upstream-freeze.json").write_bytes(raw)
    result = {"run_id": run_id, "exit": 0, "freeze_commit": args.commit, "pre_freeze_commit": ancestor,
              "files_sha256": {"upstream-freeze.json": hashlib.sha256(raw).hexdigest()},
              "verified_committed_files": verified, "split": split, "workload": workload,
              "scope": "Committed artifact identities and filename-level split audit. No test inference."}
    (evidence / "receipt.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps({"run_id": run_id, "commit": args.commit, "artifacts": len(artifacts),
                      "clips": split["clips"], "speaker_overlap": split["speaker_overlap"]}))


if __name__ == "__main__":
    main()
