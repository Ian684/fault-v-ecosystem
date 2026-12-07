"""Recompute the pinned G6 reduced-domain RTL counts without its generator."""
import argparse
from datetime import datetime, timezone
from itertools import product
import json
from pathlib import Path
import re
from uuid import uuid4

from run_rtl import ROOT, hardware_blob, sha

PIN = "072a43f3a1f33f589c3a7bce1f5848f851a5d9bb"
BASE = "v2/evidence/g6/"


def count():
    totals = [0, 0]
    # Enumerate all points of each box. Different true suffixes share a box,
    # so weight the evaluation by the number of those suffixes.
    boxes = []
    for upper in product(range(3), repeat=2):
        for step in range(3):
            for prefix in product(*(range(v + 1) for v in upper[:step])):
                corners = list(product(*([tuple([value]) for value in prefix]
                                         + [tuple(range(v + 1)) for v in upper[step:]])))
                boxes.append(corners)
    for weights in product((-1, 0, 1), repeat=6):
        for bias in product((-1, 0, 1), repeat=3):
            scores = {(a, b): tuple(bias[k] + weights[2*k]*a + weights[2*k+1]*b for k in range(3))
                      for a, b in product(range(3), repeat=2)}
            for points in boxes:
                logits = [scores[point] for point in points]
                winner = max(range(3), key=logits[0].__getitem__)
                others = tuple(k for k in range(3) if k != winner)
                if all(row[winner] > row[k] for row in logits for k in others):
                    totals[0] += len(points)
                    if min(row[winner] for row in logits) > max(row[k] for row in logits for k in others):
                        totals[1] += len(points)
    return totals


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--hardware", required=True, type=Path)
    args = cli.parse_args()
    run = datetime.now(timezone.utc).strftime("k5-g6-domain-audit-%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    out = ROOT / "evidence" / run
    out.mkdir()
    source = lambda name: hardware_blob(args.hardware, PIN, BASE + name)
    manifest = source("SHA256SUMS")
    (out / "upstream-SHA256SUMS.txt").write_bytes(manifest)
    paths = {}
    for line in manifest.decode("ascii").splitlines():
        digest, name = line.split(" *./", 1)
        paths[name] = digest
    samples = {}
    for name in ("exh_pair.log", "exh_class.log", "exh_mut_nonstrict.log", "exh_mut_norelease.log"):
        raw = source("exh/" + name)
        if sha(raw) != paths["exh/" + name]:
            raise ValueError(f"RTL raw log hash differs: {name}")
        (out / name).write_bytes(raw)
        rows = re.findall(rb"(?:ALL PASS|FAILED) scheme=\d+ .*", raw)
        if len(rows) != 1:
            raise ValueError(f"ambiguous terminal line: {name}")
        samples[name] = rows[0].decode("ascii").strip()
    expected_cases = 3**9 * (1 + 2 + 3)**2
    observed = count()
    for scheme, filename in enumerate(("exh_pair.log", "exh_class.log")):
        wanted = f"ALL PASS scheme={scheme} cases={expected_cases} checks={3 * expected_cases} certified={observed[scheme]}"
        if samples[filename] != wanted:
            raise ValueError(f"RTL results differ from the independent oracle: {filename}")
    if any(not re.fullmatch(rf"FAILED scheme=0 errors=[1-9]\d* cases={expected_cases} checks={3*expected_cases}",
                            samples[name]) for name in ("exh_mut_nonstrict.log", "exh_mut_norelease.log")):
        raise ValueError("expected both actual RTL mutations to diverge")
    report = {"run_id": run, "exit": 0, "upstream_commit": PIN, "evidence_level": "SIM",
              "scope": "Independent exact enumeration of the archived reduced-domain G6 RTL experiment.",
              "cases_per_scheme": expected_cases, "checks_per_scheme": expected_cases * 3,
              "independently_certified_counts": dict(zip(("pair", "class"), observed, strict=True)),
              "raw_terminals": samples, "files_sha256": {p.name: sha(p.read_bytes()) for p in out.iterdir()}}
    (out / "receipt.json").write_text(json.dumps(report, indent=2) + "\n", encoding="ascii", newline="\n")
    print(run, observed)


if __name__ == "__main__":
    main()
