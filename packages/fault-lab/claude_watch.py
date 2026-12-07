"""Read-only snapshot of the shared hardware handoff inputs."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import subprocess
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[2]
WATCH = ("v2/STATUS.md", "v2/G01_REPORT.md", "v2/evidence/INDEX.md",
         "v2/docs/acceptance/ACCEPTANCE.csv", "v2/docs/research/ADR",
         "v2/models/manifests", "v2/models/speech_pilot/kws10_c",
         "v2/models/paderborn", "v2/scripts/pu_eval.py", "v2/scripts/data_manifest.py",
         "v2/spec", "v2/runtime/fw", "v2/runtime/c", "v2/scripts/int8_check.py",
         "v2/rtl/feed", "v2/rtl/perf", "v2/verify/perf", "v2/verify/feed", "v2/verify/fw_v1",
         "v2/verify/b4_picorv32", "v2/evidence/g1", "v2/evidence/g3/rvfi/meta.json",
         "v2/evidence/g3/rvfi_equiv/meta.json", "v2/evidence/g8",
         "v2/asic/h2/config.json", "v2/asic/h2/flow/eco")
META_SUFFIX = {".md", ".json", ".yaml", ".yml", ".csv", ".txt", ".log",
               ".py", ".sh", ".c", ".h", ".v", ".sv"}
# This is a mutable launch argument file, not a firmware or result identity.
EXCLUDE = {"v2/verify/b4_picorv32/pico_args.txt"}


def git(repository, *argv):
    return subprocess.check_output(["git", "--no-optional-locks", *argv],
                                   cwd=repository, timeout=30)


def worktree_state(repository):
    return {
        "head": git(repository, "rev-parse", "HEAD").decode().strip(),
        "status": git(repository, "status", "--short", "--branch",
                      "--untracked-files=normal").decode("utf-8").splitlines(),
    }


def fingerprint(root, relative):
    path = root/relative
    if path.is_symlink() or not path.is_file():
        return None
    if not path.resolve(strict=True).is_relative_to(root):
        raise ValueError(f"watched hardware path escapes the checkout: {relative}")
    with path.open("rb") as stream:
        before = path.stat()
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    after = path.stat()
    if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
        raise ValueError(f"hardware file changed during read: {relative}")
    return {"sha256": digest, "size": after.st_size}


def capture(repository):
    before = worktree_state(repository)
    listing = git(repository, "ls-files", "-c", "-o", "--exclude-standard", "-z", "--", *WATCH)
    items = set(listing.decode("utf-8").split("\0")) - EXCLUDE
    # The completed result summaries are deliberately Git-ignored upstream.
    items.update(path.relative_to(repository).as_posix()
                 for path in repository.glob("v2/fpga/fw_v1/build/*/rv32im/result_b4_*.json"))
    files = {}
    for name in sorted(items):
        if Path(name).suffix.lower() in META_SUFFIX:
            identity = fingerprint(repository, name)
            if identity is not None:
                files[name] = identity
    if not files or "v2/STATUS.md" not in files:
        raise ValueError("hardware checkpoint cannot read the watched v2 status files")
    if before != worktree_state(repository):
        raise ValueError("hardware worktree changed during checkpoint; retry")
    # Observe download state without opening, moving or hashing archives in flight.
    download = repository.parent/"data/paderborn"
    sizes = {p.name:p.stat().st_size for p in sorted(download.glob("*.rar"))}
    return {**before, "watched_paths":list(WATCH), "files":files,
            "paderborn_archive_sizes_observed":sizes,
            "candidate_freeze_present":"v2/models/manifests/freeze_g1.json" in files}


def changes(before, after):
    left, right = before["files"], after["files"]
    scope_changed = before.get("watched_paths", before.get("pinned_paths")) != after.get("watched_paths")
    return {"head_changed":before["head"] != after["head"], "scope_changed":scope_changed,
            "added" if not scope_changed else "newly_observed":sorted(right.keys()-left.keys()),
            "removed" if not scope_changed else "no_longer_observed":sorted(left.keys()-right.keys()),
            "modified":sorted(name for name in left.keys()&right.keys() if left[name] != right[name])}


def main():
    cli = argparse.ArgumentParser()
    cli.add_argument("--hardware", type=Path, required=True)
    cli.add_argument("--previous", type=Path)
    args = cli.parse_args()
    snapshot = capture(args.hardware.resolve())
    prior = json.loads(args.previous.read_bytes()) if args.previous else None
    stamp = datetime.now(timezone.utc).strftime("handoff-%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    report = {"run_id":stamp,"exit":0,"purpose":"Observation of shared source state; no freeze adoption",
              "snapshot":snapshot,"previous_run":prior["run_id"] if prior else None,
              "changes":changes(prior["snapshot"], snapshot) if prior else None}
    directory = ROOT/"evidence"/stamp
    directory.mkdir()
    (directory/"receipt.json").write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print(json.dumps({"run_id":stamp,"head":snapshot["head"],"file_count":len(snapshot["files"]),
                      "candidate_freeze_present":snapshot["candidate_freeze_present"],
                      "paderborn_archives_nonempty":sum(s > 0 for s in snapshot["paderborn_archive_sizes_observed"].values()),
                      "changes":report["changes"]},indent=2))


if __name__ == "__main__":
    main()
