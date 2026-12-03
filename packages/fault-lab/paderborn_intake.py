"""Record the ADR-0012 archive identities before any split or windowing."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import subprocess
from uuid import uuid4

from data_intake import sha


BEARINGS = {
    "healthy": ("K001", "K002", "K003", "K004", "K005", "K006"),
    "outer_race_damage": ("KA04", "KA15", "KA16", "KA22", "KA30"),
    "inner_race_damage": ("KI04", "KI14", "KI16", "KI18", "KI21"),
}


def inspect_archive(directory, bearing, label, expected_size):
    archive = directory / f"{bearing}.rar"
    before = archive.stat()
    if before.st_size != expected_size:
        raise ValueError(f"{archive.name}: size differs from the download log")
    digest = sha(archive)
    listing = subprocess.run(["tar", "-tf", str(archive.resolve())], capture_output=True, text=True)
    if listing.returncode:
        raise ValueError(f"{archive.name}: {listing.stderr.strip()}")
    samples = sorted(name for name in listing.stdout.splitlines() if name.endswith(".mat"))
    pattern = re.compile(rf"{bearing}/N\d+_M\d+_F\d+_{bearing}_\d+\.mat")
    if not samples or len(samples) != len(set(samples)) or not all(map(pattern.fullmatch, samples)):
        raise ValueError(f"{archive.name}: empty, duplicate or misidentified samples")
    after = archive.stat()
    if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
        raise ValueError(f"{archive.name}: changed during intake")
    return {"file": archive.name, "class": label, "bytes": expected_size,
            "sha256": digest, "members": samples}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("directory", type=Path)
    args = cli.parse_args()
    root = Path(__file__).resolve().parents[2]
    log = (args.directory / "download.log").read_bytes()
    completed = {}
    for bearing, size in re.findall(r"^(\w+) 200 ([1-9]\d*)\r?$",
                                    log.decode("utf-8"), re.MULTILINE):
        if bearing in completed:
            raise ValueError(f"duplicate download receipt for {bearing}")
        completed[bearing] = int(size)
    required = {bearing: label for label, bearings in BEARINGS.items() for bearing in bearings}
    missing = sorted(required.keys() - completed.keys())
    if missing:
        raise SystemExit(f"Awaiting completed archives: {', '.join(missing)}")
    archives = {bearing: inspect_archive(args.directory, bearing, label, completed[bearing])
                for bearing, label in required.items()}
    run_id = datetime.now(timezone.utc).strftime("k2-paderborn-%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    folder = root / "evidence" / run_id
    folder.mkdir()
    (folder / "download.log").write_bytes(log)
    samples = sum(len(archive["members"]) for archive in archives.values())
    result = {"run_id": run_id, "exit": 0, "scope": "Archive intake and member names only.",
              "logs_sha256": {"download.log": hashlib.sha256(log).hexdigest()},
              "script_sha256": sha(Path(__file__)),
              "sample_members": samples, "archives": archives}
    (folder / "receipt.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"run_id": run_id, "archives": len(archives), "sample_members": samples}))


if __name__ == "__main__":
    main()
