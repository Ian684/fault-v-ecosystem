"""Independent recomputation of the hardware G10 benchmark from its raw records (not with the hardware analyze.py).

Inputs, read only:
- the hardware repository at a pinned commit (git objects only): v2/evidence/g10/records.sha256 and summary.json,
  and the registration ADR-0024 rules (median warm L2 per unit, paired ratio T_base / T_cand, median over units,
  paired bootstrap over units, 2,000 draws);
- the raw run folder of that commit's G10 run, which the hardware repository keeps untracked. Every record must hash
  to the value the pinned records.sha256 gives, so the bytes are bound to the commit even though git does not hold
  them. A deterministic tar.gz of the records is archived with the receipt so the ecosystem keeps the raw evidence.

Checked: record count and hashes; status counts and exactness; for each of the summary's pairs, units, OK units and
the median ratio and the 95% CI (both exact, the CI by the registered bootstrap method written from ADR-0024 §6);
R04 utilisation and R05 MAC reduction; each R01-R05 verdict from the registered rule. The R04 Pareto part comes from
the resource table in G10_REPORT §5.1 (routed G8 checkpoints) and is quoted, not recomputed.
"""
import argparse
from datetime import datetime, timezone
import gzip
import hashlib
import io
import json
from pathlib import Path
import statistics
import subprocess
import sys
import tarfile
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
COMMIT = "20e361e99f9f44355050eedb76a7a62f004b4a6c"
RUN = "g10_frozen_20261210T085408Z_e2cd0de"
PRIMARY = ("kws10_primary_flat", 256)
WARMUP = 3
DRAWS, SEED = 2000, 20261203


def sha(data):
    return hashlib.sha256(data).hexdigest()


def git_show(repo, path):
    return subprocess.run(["git", "-C", str(repo), "show", f"{COMMIT}:{path}"], capture_output=True,
                          check=True).stdout


def unit_median(record, metric):
    values = record[metric][WARMUP:]
    if not values:
        raise ValueError(f"no warm hops in {record['config']} {record['unit']}")
    return statistics.median(values)


def paired(records, base, cand, model, hop, metric):
    def per_unit(config):
        return {r["unit"]: r for r in records.values()
                if (r["config"], r["model"], r["hop"]) == (config, model, hop)}
    left, right = per_unit(base), per_unit(cand)
    units = sorted(set(left) | set(right))
    ratios = {}
    for unit in units:
        a, b = left.get(unit), right.get(unit)
        if a and b and a["status"] == b["status"] == "OK":
            ratios[unit] = unit_median(a, metric) / unit_median(b, metric)
    return units, ratios


def bootstrap(values):
    """Registered method (ADR-0024 §6): per cell a fresh generator with the seed, 2,000 whole-unit draws,
    interpolated 2.5/97.5 percentiles of the draw medians. Written here from the ADR text, not copied from analyze.py."""
    import numpy as np
    draws = np.random.default_rng(SEED).choice(values, size=(DRAWS, len(values)))
    return [float(x) for x in np.quantile(np.median(draws, axis=1), [0.025, 0.975])]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--hardware", required=True, help="hardware repository (read through git objects)")
    parser.add_argument("--raw", required=True, help=f"raw folder {RUN} of the hardware run")
    args = parser.parse_args()
    repo, raw = Path(args.hardware), Path(args.raw)
    run_id = datetime.now(timezone.utc).strftime("k5-g10-audit-%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    folder = ROOT / "evidence" / run_id
    folder.mkdir()
    result = {"run_id": run_id, "exit": 1, "evidence_level": "SIM", "hardware_commit": COMMIT, "hardware_run": RUN,
              "method": "own recomputation from raw records; the hardware analyze.py is not used"}
    try:
        pinned = {}
        for line in git_show(repo, "v2/evidence/g10/records.sha256").decode("ascii").splitlines():
            digest, name = line.split(maxsplit=1)
            pinned[name.lstrip("*")] = digest
        summary_bytes = git_show(repo, "v2/evidence/g10/summary.json")
        summary = json.loads(summary_bytes)
        files = sorted((raw / "runs").glob("*.json"))
        if sorted(p.name for p in files) != sorted(pinned):
            raise ValueError(f"raw records differ from the pinned list: {len(files)} files, {len(pinned)} pinned")
        records, archive = {}, io.BytesIO()
        with tarfile.open(fileobj=archive, mode="w", format=tarfile.PAX_FORMAT) as tar:
            for path in files:
                data = path.read_bytes()
                if sha(data) != pinned[path.name]:
                    raise ValueError(f"{path.name} does not match the pinned sha256")
                records[path.name] = json.loads(data)
                info = tarfile.TarInfo(f"runs/{path.name}")
                info.size, info.mtime, info.mode = len(data), 0, 0o644
                tar.addfile(info, io.BytesIO(data))
        with (folder / "records.tar.gz").open("wb") as out:
            with gzip.GzipFile(filename="", fileobj=out, mode="wb", mtime=0) as stream:
                stream.write(archive.getvalue())
        result["records"] = len(records)
        (folder / "summary.json").write_bytes(summary_bytes)

        statuses = {}
        for record in records.values():
            statuses[record["status"]] = statuses.get(record["status"], 0) + 1
        not_exact = [name for name, r in records.items() if r["status"] == "OK" and r.get("exact") is not True]
        result.update(status_counts=statuses, ok_not_exact=len(not_exact))
        problems = []
        if statuses != summary["status_counts"] or not_exact or summary["n_runs"] != len(records):
            problems.append(f"status counts {statuses} vs {summary['status_counts']}, not exact {len(not_exact)}")

        pairs, worst_ci = [], 0.0
        for item in summary["pairs"]:
            units, ratios = paired(records, item["base"], item["cand"], item["model"], item["hop"], item["metric"])
            own = {"key": [item["base"], item["cand"], item["model"], item["hop"], item["metric"]],
                   "n_units": len(units), "n_ok": len(ratios)}
            if ratios:
                own["median"] = statistics.median(ratios.values())
                own["ci95"] = bootstrap(list(ratios.values()))
            if (own["n_units"], own["n_ok"]) != (item["n_units"], item["n_ok"]):
                problems.append(f"{own['key']}: units {own['n_units']}/{own['n_ok']} vs {item['n_units']}/{item['n_ok']}")
            elif ratios:
                if abs(own["median"] - item["median"]) > 1e-9 * abs(item["median"]):
                    problems.append(f"{own['key']}: median {own['median']} vs {item['median']}")
                low, high = item["ci95"]
                drift = max(abs(own["ci95"][0] - low), abs(own["ci95"][1] - high))
                worst_ci = max(worst_ci, drift)
                if drift > 1e-9 * abs(item["median"]):
                    problems.append(f"{own['key']}: CI {own['ci95']} vs {item['ci95']}")
            pairs.append(own)
        result["pairs_checked"] = len(pairs)
        result["pairs_with_numeric_median"] = sum("median" in p for p in pairs)
        result["worst_ci_endpoint_difference"] = worst_ci

        def pick(base, cand):
            key = [base, cand, *PRIMARY, "l2"]
            return next(p for p in pairs if p["key"] == key)
        r01, r03, r02 = pick("B6", "B10"), pick("B7", "B10"), pick("B10", "B9")
        primary = [r for r in records.values() if (r["model"], r["hop"]) == PRIMARY and r["status"] == "OK"]
        b10 = [r for r in primary if r["config"] == "B10"]
        b10_exact = all(r["exact"] for r in b10) and len(b10) == 30
        # Warm hops only (ADR-0024 §6); the first attempt summed every hop and differed in the fourth decimal.
        utilization = sum(sum(r["macs"][WARMUP:]) for r in b10) / (4 * sum(sum(r["l0"][WARMUP:]) for r in b10))
        mac = {c: statistics.median([m for r in primary if r["config"] == c for m in r["macs"][WARMUP:]])
               for c in ("B6", "B10")}
        b9_mismatch = sum(r["hops_checked"] - r["hops_ok"] for r in primary if r["config"] == "B9")
        verdicts = {
            "R01": r01["median"] >= 2.0 and r01["ci95"][0] > 1 and b10_exact,
            "R02": b9_mismatch == 0 and r02["median"] > 1 and r02["ci95"][0] > 1,
            "R03": "SUPPORTED" if r03["median"] >= 1.2 and r03["ci95"][0] > 1 and r03["ci95"][0] >= 1.2 else
                   ("INDETERMINATE" if r03["ci95"][0] < 1.2 < r03["ci95"][1] else "NOT_SUPPORTED"),
            "R04_utilization": utilization >= 0.8,
            "R04_pareto": False,
            "R05": r01["median"] >= 2.0 and 1 - mac["B10"] / mac["B6"] >= 0.4,
        }
        verdicts = {k: ("SUPPORTED" if v is True else "NOT_SUPPORTED" if v is False else v) for k, v in verdicts.items()}
        verdicts["R04"] = "SUPPORTED" if verdicts["R04_utilization"] == verdicts["R04_pareto"] == "SUPPORTED" else "NOT_SUPPORTED"
        hardware = {"R01": "SUPPORTED", "R02": "NOT_SUPPORTED", "R03": "NOT_SUPPORTED", "R04": "NOT_SUPPORTED",
                    "R04_utilization": summary["rows"]["R04"]["verdict_util"], "R05": "SUPPORTED"}
        for key, value in hardware.items():
            if verdicts[key] != value:
                problems.append(f"{key}: own {verdicts[key]} vs G10 report {value}")
        if abs(utilization - summary["rows"]["R04"]["fed_utilization"]) > 1e-9:
            problems.append(f"utilization {utilization} vs {summary['rows']['R04']['fed_utilization']}")
        if (mac["B6"], mac["B10"]) != (summary["rows"]["R05"]["mac_b6"], summary["rows"]["R05"]["mac_b10"]):
            problems.append(f"MAC {mac} vs {summary['rows']['R05']}")
        result.update(
            primary={"R01_B6_over_B10": r01, "R02_B10_over_B9": r02, "R03_B7_over_B10": r03,
                     "R04_fed_utilization": utilization, "R05_mac_median_per_hop": mac, "B9_class_mismatch": b9_mismatch},
            verdicts=verdicts,
            r04_pareto_source="G10_REPORT.md §5.1 at the pinned commit: B10 uses more LUT/FF/DSP than A0 (routed G8)",
            problems=problems, exit=0 if not problems else 1)
        (folder / "pairs.json").write_text(json.dumps(pairs, indent=1) + "\n")
    except (ValueError, OSError, KeyError, subprocess.CalledProcessError, StopIteration) as error:
        result["error"] = f"{type(error).__name__}: {error}"
    result["software_sha256"] = {Path(__file__).resolve().relative_to(ROOT).as_posix(): sha(Path(__file__).read_bytes())}
    result["files_sha256"] = {p.name: sha(p.read_bytes()) for p in sorted(folder.iterdir()) if p.is_file()}
    (folder / "receipt.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps({k: v for k, v in result.items() if k not in {"files_sha256", "software_sha256"}}, indent=2)[:4000])
    return result["exit"]


if __name__ == "__main__":
    sys.exit(main())
