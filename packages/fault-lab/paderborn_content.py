"""Validate waveform containers from the recorded Paderborn archives."""
import argparse
from collections import Counter
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory
from uuid import uuid4

import numpy as np
import scipy
from scipy.io import loadmat

from data_intake import sha
from paderborn_intake import BEARINGS


SIGNALS = ("phase_current_1", "phase_current_2", "vibration_1")


def inspect_recording(path):
    record = loadmat(path, variable_names=[path.stem], simplify_cells=True)[path.stem]
    channels = {channel["Name"]: channel for channel in record["Y"]}
    if len(channels) != len(record["Y"]):
        raise ValueError(f"{path.name}: duplicate channel name")
    axis = record["X"][channels[SIGNALS[0]]["XIndex"] - 1]
    time = axis["Data"]
    if (time.ndim != 1 or time.size < 2 or not np.isfinite(time).all()
            or not (np.diff(time) > 0).all()):
        raise ValueError(f"{path.name}: invalid timestamps")
    for name in SIGNALS:
        channel = channels[name]
        data = channel["Data"]
        if (channel["XIndex"] != channels[SIGNALS[0]]["XIndex"]
                or channel["Raster"] != axis["Raster"] or data.shape != time.shape
                or not np.isfinite(data).all() or data.min() == data.max()):
            raise ValueError(f"{path.name}: invalid {name} waveform")
    duration = float(time[-1] - time[0])
    return {"sha256": sha(path), "samples": int(time.size), "raster": axis["Raster"],
            "duration_seconds": duration, "average_hz": (time.size - 1) / duration}


def inspect_bearing(source, scratch, bearing, info):
    archive = source / f"{bearing}.rar"
    expected = sorted(info["members"])
    pattern = re.compile(rf"{bearing}/N\d+_M\d+_F\d+_{bearing}_\d+\.mat")
    if not expected or len(set(expected)) != len(expected) or not all(map(pattern.fullmatch, expected)):
        raise ValueError(f"{bearing}: invalid receipt member list")
    if archive.stat().st_size != info["bytes"] or sha(archive) != info["sha256"]:
        raise ValueError(f"{archive.name}: archive identity changed")
    with TemporaryDirectory(dir=scratch, prefix=f"paderborn-{bearing}-") as temporary:
        listing = subprocess.run(
            ["tar", "-xf", str(archive.resolve()), "-C", temporary, "--", *expected],
            capture_output=True, text=True,
        )
        if listing.returncode:
            raise ValueError(f"{archive.name}: {listing.stderr.strip()}")
        folder = Path(temporary)
        actual = {path.relative_to(folder).as_posix() for path in folder.rglob("*.mat")}
        if actual != set(expected):
            raise ValueError(f"{archive.name}: extracted membership differs from receipt")
        return {member: inspect_recording(folder / member) for member in expected}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("archive_receipt", type=Path)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[2]
    source = json.loads(args.archive_receipt.read_bytes())
    required = {bearing: label for label, bearings in BEARINGS.items() for bearing in bearings}
    if source["exit"] or {k: v["class"] for k, v in source["archives"].items()} != required:
        raise ValueError("archive receipt does not match ADR-0012 bearing membership")
    scratch = root / ".tooling"
    scratch.mkdir(exist_ok=True)
    recordings = {}
    for bearing, info in source["archives"].items():
        recordings.update(inspect_bearing(args.directory, scratch, bearing, info))
        print(f"{bearing}: {len(info['members'])} recordings", flush=True)
    if len(recordings) != source["sample_members"]:
        raise ValueError("recording count differs from archive receipt")
    hashes = Counter(record["sha256"] for record in recordings.values())
    repeated = sum(count - 1 for count in hashes.values())
    if repeated:
        raise ValueError(f"{repeated} repeated recording content hashes")
    rates = [record["average_hz"] for record in recordings.values()]
    counts = [record["samples"] for record in recordings.values()]
    run_id = datetime.now(timezone.utc).strftime("k2-paderborn-content-%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    folder = root / "evidence" / run_id
    folder.mkdir()
    summary = {"run_id": run_id, "exit": 0, "recordings_checked": len(recordings),
               "channels_checked_per_recording": list(SIGNALS), "duplicate_recording_hashes": repeated,
               "sample_count_range": [min(counts), max(counts)],
               "observed_average_hz_range": [min(rates), max(rates)]}
    result = {**summary, "scope": "Container integrity and waveform metadata, no split or evaluation.",
              "archive_receipt_sha256": sha(args.archive_receipt), "script_sha256": sha(Path(__file__)),
              "numpy": np.__version__, "scipy": scipy.__version__, "recordings": recordings}
    (folder / "receipt.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps(summary))


if __name__ == "__main__":
    main()
