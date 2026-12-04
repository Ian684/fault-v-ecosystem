"""Compare the sweep frontier with an independent all-pairs reference."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
from random import Random
import sys
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fv import ROOT, read_json, sha

sys.path.insert(0, str(ROOT / "packages/fault-lab"))
from release_check import verified_receipt
from sweep import frontier

SEED = 826090
TABLES = 144


def tables():
    rand = Random(SEED)
    for n in range(TABLES):
        directions = ("min", "max") if n % 2 else ("max", "min")
        objectives = {"lut_count": directions[0], "setup_slack_ns": directions[1]}
        constraints = {"lut_count": {"max": 4}, "setup_slack_ns": {"min": -1}}
        rows, eligible = [], []
        for ident in range(20):
            lut, slack = rand.randrange(7), rand.randrange(-3, 4)
            group, level = rand.choice(("A", "B")), rand.choice(("SIM", "SYNTH"))
            control = rand.randrange(8) if ident >= 3 else -1
            if ident < 2:
                lut, slack, group, level = 2, 0, "ties", "SYNTH"
            row = {"id": str(ident), "group": group, "evidence_level": level, "status": "PASS",
                   "metrics": {"lut_count": {"value": lut, "unit": "LUT"},
                               "setup_slack_ns": {"value": slack, "unit": "ns"}}}
            rows.append(row)
            if control == 0:
                row["metrics"]["setup_slack_ns"]["value"] = float("nan")
            elif control == 1:
                row["metrics"]["lut_count"]["unit"] = "mm2"
            elif control == 2:
                del row["metrics"]["lut_count"]
            elif control == 3:
                row["status"] = "TIMED_OUT"
            elif lut <= 4 and slack >= -1:
                eligible.append((ident, group, level, lut, slack))

        def worse(a, b):
            x, y = a[-2:]
            u, v = b[-2:]
            if a[1:3] != b[1:3] or (x, y) == (u, v):
                return False
            return x >= u and y <= v if n % 2 else x <= u and y >= v

        oracle = {str(a[0]) for a in eligible if not any(worse(a, b) for b in eligible)}
        result = frontier(rows, objectives, constraints)
        points = {ident for group in result["groups"] for ident in group["ids"]}
        excluded = set(result["excluded"])
        expected_excluded = {row["id"] for row in rows} - {str(a[0]) for a in eligible}
        if points != oracle or excluded != expected_excluded or not {"0", "1"} <= points:
            raise ValueError(f"Pareto order or eligibility disagrees with reference in table {n}")


def observe(path):
    batch = read_json(path.read_bytes())
    for item in batch["candidates"]:
        if item["status"] != "PASS":
            raise ValueError("live synthesis batch did not pass")
        source = item["receipt"]
        child = verified_receipt(ROOT / "evidence", source["id"], source["sha256"], sha, read_json)
        source_dir = ROOT / "evidence" / source["id"]
        area_line = next(line for line in (source_dir / "utilization.txt").read_text().splitlines()
                         if line.startswith("| Slice LUTs"))
        timing = (source_dir / "timing.txt").read_text().split("| Design Timing Summary", 1)[1].splitlines()
        fields = next(timing[index + 2].split() for index, line in enumerate(timing) if "TNS Failing Endpoints" in line)
        actual = {"lut_count": int(area_line.split("|")[2].strip()), "setup_slack_ns": float(fields[0])}
        expected = {metric: data["value"] for metric, data in item["metrics"].items()}
        if actual != expected or child["exit"] != 0 or child["variant"] != item["id"]:
            raise ValueError(f"synthesis report and sweep disagree: {item['id']}")
    return batch


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--fresh", type=Path)
    cli.add_argument("--cached", type=Path)
    cli.add_argument("--timeout-run", type=Path, action="append", default=[])
    args = cli.parse_args()
    if (args.fresh is None) != (args.cached is None):
        cli.error("--fresh and --cached must be supplied together")
    tables()
    run_id = datetime.now(timezone.utc).strftime("k5-sweep-validation-%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    folder = ROOT / "evidence" / run_id
    folder.mkdir()
    result = {"run_id": run_id, "exit": 0, "oracle_tables": TABLES, "fixture_seed": SEED,
              "tool_test": "mixed min/max directions, ties, feasibility, failed, null, NaN and mixed units"}
    if args.fresh and args.cached:
        fresh = observe(args.fresh)
        cached = observe(args.cached)
        if (not all(not row["cached"] for row in fresh["candidates"])
                or not all(row["cached"] for row in cached["candidates"])
                or fresh["pareto"] != cached["pareto"] or len(fresh["candidates"]) < 3
                or [row["receipt"] for row in fresh["candidates"]] != [row["receipt"] for row in cached["candidates"]]):
            raise ValueError("live synthesis cache did not reuse the same verified outputs")
        result.update(fresh=fresh["run_id"], cached=cached["run_id"], design=fresh["pareto"])
    if args.timeout_run:
        repetitions = []
        for path in args.timeout_run:
            sample = read_json(path.read_bytes())
            [row] = sample["candidates"]
            reference = row["receipt"]
            failed = verified_receipt(ROOT / "evidence", reference["id"], reference["sha256"], sha, read_json)
            raw = read_json((ROOT / "evidence" / reference["id"] / "vivado.json").read_bytes())
            if (sample["exit"] != 1 or row["status"] != "TIMED_OUT" or row["cached"] or failed["exit"] != 1
                    or raw["exit"] is not None or not 1 <= raw["elapsed_seconds"] <= 5
                    or row["metrics"] or sample["pareto"]["groups"]):
                raise ValueError("live timeout escaped its bound or exposed a result")
            repetitions.append({"run_id": sample["run_id"], "cache_key": row["cache_key"],
                                "child": reference["id"], "seconds": raw["elapsed_seconds"]})
        if len({item["cache_key"] for item in repetitions}) != 1 or len(repetitions) < 2 or len({
                item["child"] for item in repetitions}) != len(repetitions):
            raise ValueError("did not repeat the same timeout configuration with independent executions")
        result["timeouts"] = repetitions
    (folder / "receipt.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(run_id)


if __name__ == "__main__":
    main()
