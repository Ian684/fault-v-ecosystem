"""Read-only H2 routing marker audit. A snapshot is not signoff evidence."""
import argparse
from collections import Counter
from datetime import datetime, timezone
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import re
import subprocess
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[2]
SCOPE = Path("v2/asic/h2/flow/analysis")
MARKER = re.compile(r"DRC - iter (\d+)\|([^\t]+)\t([^\t]+)" + r"\t(-?\d+(?:\.\d+)?)" * 4)


def summarize(raw, last):
    iterations = Counter()
    counts = Counter()
    layers = Counter()
    final = []
    for line in raw.decode("ascii").splitlines():
        if not line.strip():
            continue
        match = MARKER.fullmatch(line)
        if not match:
            raise ValueError("invalid marker row")
        iteration, rule, layer, x0, y0, x1, y1 = match.groups()
        index = int(iteration)
        if not 1 <= index <= last or Decimal(x0) > Decimal(x1) or Decimal(y0) > Decimal(y1):
            raise ValueError("invalid iteration or marker box")
        iterations[index] += 1
        if index == last:
            counts[rule] += 1
            layers[layer] += 1
            final.append(line)
    if last not in iterations:
        raise ValueError("no marker records at requested last iteration")
    return {"counts": dict(sorted(iterations.items())), "last_iteration_markers": iterations[last],
            "iterations_without_exported_records": sorted(set(range(1, last + 1)) - iterations.keys()),
            "last_iteration_rules": dict(counts), "last_iteration_layers": dict(layers)}, final


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--hardware", type=Path, required=True)
    args = cli.parse_args()
    head = subprocess.check_output(["git", "-C", str(args.hardware), "rev-parse", "HEAD"], text=True).strip()
    stamp = datetime.now(timezone.utc).strftime("k5-h2-marker-audit-%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    folder = ROOT / "evidence" / stamp
    folder.mkdir()
    snapshots = {}
    for label, last in (("p860x590", 50), ("p860x590k2", 27), ("p860x590k4", 23), ("p860x590k4", 36)):
        name = f"markers_{label}_it{last}.tsv"
        raw = (args.hardware / SCOPE / name).read_bytes()
        result, final = summarize(raw, last)
        (folder / f"{label}-it{last}.tsv").write_bytes(("\n".join(final) + "\n").encode("ascii"))
        snapshots[name] = {"origin": (SCOPE / name).as_posix(), "working_source_sha256": hashlib.sha256(raw).hexdigest(),
                           **result}
    verified_head = subprocess.check_output(["git", "-C", str(args.hardware), "rev-parse", "HEAD"], text=True).strip()
    if verified_head != head:
        raise ValueError("upstream HEAD changed during the snapshot")
    expected = (args.hardware / SCOPE / "it50_only.tsv").read_text(encoding="ascii").splitlines()
    actual = (folder / "p860x590-it50.tsv").read_text(encoding="ascii").splitlines()
    # Upstream exported the same iteration separately as a cross-check.
    if Counter(line for line in expected if line.strip()) != Counter(actual):
        raise ValueError("last iteration disagrees with the separate iteration-50 capture")
    report = {"run_id": stamp, "exit": 0, "upstream_head_observed": head, "evidence_level": "ROUTE_WORKING_SNAPSHOT",
              "scope": "Uncommitted H2 marker exports only. No finalized route, LVS, STA, area, or energy.",
              "snapshots": snapshots, "files_sha256": {item.name: hashlib.sha256(item.read_bytes()).hexdigest()
                                                       for item in sorted(folder.iterdir())}}
    (folder / "receipt.json").write_text(json.dumps(report, indent=2) + "\n", encoding="ascii", newline="\n")
    print(stamp, {name: summary["last_iteration_markers"] for name, summary in snapshots.items()})


if __name__ == "__main__":
    main()
