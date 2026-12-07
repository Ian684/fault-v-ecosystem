"""Recalculate the archived G7 candidate validity and routed FPGA frontier."""
import argparse
import csv
from datetime import datetime, timezone
from decimal import Decimal
import io
import json
from pathlib import Path
from statistics import median
from uuid import uuid4

from run_rtl import ROOT, hardware_blob, sha

PIN = "072a43f3a1f33f589c3a7bce1f5848f851a5d9bb"
BASE = "v2/evidence/g7/"


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--hardware", type=Path, required=True)
    args = cli.parse_args()
    read = lambda name: hardware_blob(args.hardware, PIN, BASE + name)
    inventory = dict(line.split(" *./", 1)[::-1] for line in read("SHA256SUMS").decode("ascii").splitlines())
    sources = {}
    archive_checkout_bytes = []

    def verified(name):
        raw = read(name)
        if sha(raw) != inventory[name]:
            archived = (args.hardware / BASE / name).read_bytes()
            if sha(archived) != inventory[name] or archived.replace(b"\r\n", b"\n") != raw:
                raise ValueError(f"upstream digest mismatch: {name}")
            archive_checkout_bytes.append(name)
        sources[name] = raw
        return raw

    rows = list(csv.DictReader(io.StringIO(verified("dse_raw.csv").decode("utf-8-sig"))))
    if {row["id"] for row in rows} != {f"C{i:02d}" for i in range(1, 14)} or len(rows) != 13:
        raise ValueError("candidate registry differs from the archived campaign")
    valid = {}
    for row in rows:
        ident = row["id"]
        source = json.loads(verified(f"dse_rows/{ident}.json"))
        if source["id"] != ident:
            raise ValueError(f"wrong candidate receipt: {ident}")
        passed = True
        for label in ("sp", "f9"):
            sim = source[f"sim_{label}"]
            verdict = sim["verdict"]
            if verdict != row[f"sim_{label}"]:
                raise ValueError(f"wrong verdict for {ident}/{label}")
            if verdict != "PASS":
                passed = False
                continue
            raw = json.loads(verified(f"soc_runs/work_dse_{ident}_{label}.json"))
            cycles = raw["cycles_per_hop"]
            if (raw["verdict"] != "PASS" or raw["hops_ok"] != 12 or len(cycles) != raw["hops_ok"] - 1
                    or median(cycles[4:]) != int(row[f"{label}_cycles_per_hop"])
                    or median(cycles[4:]) != sim["cycles_per_hop"]):
                raise ValueError(f"wrong steady-state median for {ident}/{label}")
        synth = source["synth"]
        is_valid = passed and synth["status"] == "ROUTED"
        if (str(is_valid) != row["valid"] or synth["lut"] != int(row["lut"])
                or synth["status"] != row["synth"] or Decimal(row["wns_ns"]) >= 0):
            raise ValueError(f"candidate feasibility or synthesis identity differs: {ident}")
        if is_valid:
            hz = Decimal(str(synth["fmax_mhz"]))
            latency = Decimal(row["sp_cycles_per_hop"]) / hz
            if abs(latency - Decimal(row["sp_latency_us"])) > Decimal("0.06"):
                raise ValueError(f"wrong derived latency for {ident}")
            valid[ident] = (synth["lut"], Decimal(row["sp_latency_us"]))
    frontier = sorted(i for i, a in valid.items() if not any(
        b != a and b[0] <= a[0] and b[1] <= a[1] for b in valid.values()))
    archived = sorted(row["id"] for row in csv.DictReader(io.StringIO(verified("dse_pareto.csv").decode("utf-8-sig"))))
    if frontier != archived or len(valid) != 9:
        raise ValueError("independently computed Pareto frontier differs")
    run = datetime.now(timezone.utc).strftime("k8-g7-dse-audit-%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    output = ROOT / "evidence" / run
    output.mkdir()
    (output / "recomputed.json").write_text(json.dumps({"valid": valid, "frontier": frontier}, default=str, indent=2) + "\n",
                                           encoding="ascii", newline="\n")
    report = {"run_id": run, "exit": 0, "upstream_commit": PIN, "evidence_level": "ARCHIVE_REVIEW",
              "scope": "G7 FPGA routed comparison with SIM cycles and derived speech latency; includes CWRU pilot.",
              "candidate_count": len(rows), "valid_count": len(valid), "pareto_ids": frontier,
              "archive_hash_uses_checkout_line_endings": archive_checkout_bytes,
              "source_files_sha256": {name: sha(raw) for name, raw in sources.items()},
              "files_sha256": {"recomputed.json": sha((output / "recomputed.json").read_bytes())}}
    (output / "receipt.json").write_text(json.dumps(report, indent=2) + "\n", encoding="ascii", newline="\n")
    print(run, frontier)


if __name__ == "__main__":
    main()
