"""Independent recomputation of the hardware G10b benchmark (O07, PTB-XL ECG, ADR-0037) from its raw records.

Not used as an oracle: the hardware analyze.py, common.py and docs/reviews/g10b_audit/recompute.py. Their summary is
compared, never trusted.

Inputs, read only:
- the hardware repository at a pinned commit (git objects only): the frozen run folder (summary.json,
  raw_cells.sha256, test_streams_manifest.json) and registry.json;
- the raw per-cell records, which the hardware repository keeps outside git
  (data/derived/g10b/frozen/runs/*.json). Every record must hash to raw_cells.sha256, so the bytes are bound to the
  commit. A deterministic tar.gz of the records is archived with the receipt.

Rules, written here from ADR-0037 §3/§6 and ADR-0024 §6: per unit the median of warm L2 (hops >= 3); per unit the
paired ratio base/cand; median over units; 95% CI from 2,000 whole-unit bootstrap draws (fresh generator with the
registered seed per cell, interpolated 2.5/97.5 percentiles of the draw medians). G10b-R: B6/B10 >= 2.0, CI excluding
1, B10 exact on every hop. G10b-J: B7/B10 >= 1.20 with CI excluding 1 is SUPPORTED; a CI straddling 1.20 is
INDETERMINATE; otherwise NOT_SUPPORTED.

First run (2026-12-21, not kept): units sorted as strings gave one CI endpoint 3e-6 off (B6/B10 ecg5_gap hop 128); the
bootstrap draws depend on unit order, and the registered order is fold-10 ecg_id order, now used.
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

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
COMMIT = "b52a285"
RUN = "v2/evidence/runs/g10b_frozen_20261221T015517Z_2f2a079"
REGISTRY = "v2/benchmarks/g10b/registry.json"
WARMUP, DRAWS, SEED, UNITS = 3, 2000, 20261203, 30
PRIMARY = ("ecg5_flat", 32)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def git_show(repo, path, commit):
    return subprocess.run(["git", "-C", str(repo), "show", f"{commit}:{path}"], capture_output=True,
                          check=True).stdout


def unit_median(record):
    values = record["l2"][WARMUP:]
    if not values:
        raise ValueError(f"no warm hops in {record['config']} {record['unit']}")
    return statistics.median(values)


def bootstrap(values):
    draws = np.random.default_rng(SEED).choice(values, size=(DRAWS, len(values)))
    return [float(x) for x in np.quantile(np.median(draws, axis=1), [0.025, 0.975])]


def paired(records, base, cand, model, hop):
    def per_unit(config):
        return {r["unit"]: r for r in records if (r["config"], r["model"], r["hop"]) == (config, model, hop)}
    left, right = per_unit(base), per_unit(cand)
    # Registered unit order (fold-10 ecg_id order, ADR-0037 §3): the bootstrap draws depend on the order.
    units = sorted(set(left) | set(right), key=int)
    ratios = {u: unit_median(left[u]) / unit_median(right[u]) for u in units
              if u in left and u in right and left[u]["status"] == right[u]["status"] == "OK"}
    own = {"key": [base, cand, model, hop, "l2"], "n_units": len(units), "n_ok": len(ratios), "units": units}
    if ratios:
        own["median"] = statistics.median(ratios.values())
        own["ci95"] = bootstrap(list(ratios.values()))
    return own


def verdict_r(pair, b10_exact):
    return "SUPPORTED" if pair["median"] >= 2.0 and pair["ci95"][0] > 1 and b10_exact else "NOT_SUPPORTED"


def verdict_j(pair):
    low, high = pair["ci95"]
    if pair["median"] >= 1.2 and low > 1 and low >= 1.2:
        return "SUPPORTED"
    if low < 1.2 < high:
        return "INDETERMINATE"
    return "NOT_SUPPORTED"


def check(records, pinned_units, summary):
    """Every check on already hash-bound records. Returns (problems, result fields)."""
    problems = []
    statuses = {}
    for r in records:
        statuses[r["status"]] = statuses.get(r["status"], 0) + 1
        if r["status"] != "OK" or r.get("exact") is not True or r["hops_ok"] != r["hops_checked"]:
            problems.append(f"{r['config']} {r['model']} {r['hop']} {r['unit']}: status {r['status']}, "
                            f"exact {r.get('exact')}, hops {r['hops_ok']}/{r['hops_checked']}")
        if len(r["l2"]) != r["hops_checked"]:
            problems.append(f"{r['config']} {r['model']} {r['hop']} {r['unit']}: {len(r['l2'])} L2 values")
    cells = {(r["config"], r["model"], r["hop"]) for r in records}
    for cell in sorted(cells):
        units = {r["unit"] for r in records if (r["config"], r["model"], r["hop"]) == cell}
        if units != pinned_units:
            problems.append(f"{cell}: units {sorted(units)} differ from the registered {UNITS}")
    pairs = []
    for item in summary["pairs"]:
        own = paired(records, item["base"], item["cand"], item["model"], item["hop"])
        if (own["n_units"], own["n_ok"]) != (item["n_units"], item["n_ok"]):
            problems.append(f"{own['key']}: units {own['n_units']}/{own['n_ok']} vs {item['n_units']}/{item['n_ok']}")
        elif "median" in own:
            if abs(own["median"] - item["median"]) > 1e-9 * abs(item["median"]):
                problems.append(f"{own['key']}: median {own['median']} vs {item['median']}")
            if max(abs(a - b) for a, b in zip(own["ci95"], item["ci95"])) > 1e-9 * abs(item["median"]):
                problems.append(f"{own['key']}: CI {own['ci95']} vs {item['ci95']}")
        own.pop("units")
        pairs.append(own)

    def pick(base):
        return next(p for p in pairs if p["key"] == [base, "B10", *PRIMARY, "l2"])
    b10 = [r for r in records if (r["config"], r["model"], r["hop"]) == ("B10", *PRIMARY)]
    b10_exact = len(b10) == UNITS and all(r["exact"] is True and r["hops_ok"] == r["hops_checked"] for r in b10)
    rows = {"G10b-R": verdict_r(pick("B6"), b10_exact), "G10b-J": verdict_j(pick("B7"))}
    for row, value in rows.items():
        if summary["rows"][row]["verdict"] != value:
            problems.append(f"{row}: own {value} vs hardware {summary['rows'][row]['verdict']}")
    return problems, {"status_counts": statuses, "pairs": pairs, "verdicts": rows,
                      "primary": {"G10b-R_B6_over_B10": pick("B6"), "G10b-J_B7_over_B10": pick("B7")},
                      "b10_primary_exact": b10_exact}


def load(repo, raw, commit):
    pinned = {}
    for line in git_show(repo, f"{RUN}/raw_cells.sha256", commit).decode("ascii").splitlines():
        digest, name = line.split(maxsplit=1)
        pinned[name.lstrip("*")] = digest
    files = sorted(raw.glob("*.json"))
    if sorted(p.name for p in files) != sorted(pinned):
        raise ValueError(f"raw records differ from the pinned list: {len(files)} files, {len(pinned)} pinned")
    manifest = json.loads(git_show(repo, f"{RUN}/test_streams_manifest.json", commit))
    streams = {name.split("/", 1)[1].removesuffix(".npy"): digest for name, digest in manifest["files"].items()}
    records, blobs = [], {}
    for path in files:
        data = path.read_bytes()
        if sha(data) != pinned[path.name]:
            raise ValueError(f"{path.name} does not match the pinned sha256")
        record = json.loads(data)
        if record.get("stream_sha256") != streams.get(record["unit"]):
            raise ValueError(f"{path.name}: stream hash is not the registered unit's stream")
        records.append(record)
        blobs[path.name] = data
    return records, blobs, set(streams), manifest


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--hardware", default=str(ROOT.parent / "Fault_V2_Diamond" / "fault-v"))
    parser.add_argument("--raw", default=str(ROOT.parent / "Fault_V2_Diamond" / "data" / "derived" / "g10b" / "frozen"
                                             / "runs"))
    parser.add_argument("--out", action="store_true", help="write the receipt and archive under evidence/")
    args = parser.parse_args()
    repo, raw = Path(args.hardware), Path(args.raw)
    commit = subprocess.run(["git", "-C", str(repo), "rev-parse", COMMIT], capture_output=True, text=True,
                            check=True).stdout.strip()
    run_id = datetime.now(timezone.utc).strftime("k5-g10b-audit-%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    result = {"run_id": run_id, "exit": 1, "evidence_level": "SIM", "hardware_commit": commit, "hardware_run": RUN,
              "method": "own recomputation from raw records (ADR-0037 §6, ADR-0024 §6); hardware analyze.py, "
                        "common.py and recompute.py are not used"}
    folder = None
    try:
        registry = json.loads(git_show(repo, REGISTRY, commit))
        stats = registry["statistics"]
        if (stats["warmup"], stats["draws"], stats["seed"], registry["units"], registry["frozen"]) != \
                (WARMUP, DRAWS, SEED, UNITS, True) or tuple(registry["primary"][k] for k in ("model", "hop")) != PRIMARY:
            raise ValueError("registry parameters differ from the ones this audit implements")
        summary_bytes = git_show(repo, f"{RUN}/summary.json", commit)
        records, blobs, units, _ = load(repo, raw, commit)
        if len(units) != UNITS:
            raise ValueError(f"{len(units)} registered units, expected {UNITS}")
        problems, fields = check(records, units, json.loads(summary_bytes))
        result.update(records=len(records), registered_units=sorted(units, key=int), **fields, problems=problems,
                      exit=0 if not problems else 1)
        if args.out:
            folder = ROOT / "evidence" / run_id
            folder.mkdir()
            archive = io.BytesIO()
            with tarfile.open(fileobj=archive, mode="w", format=tarfile.PAX_FORMAT) as tar:
                for name in sorted(blobs):
                    info = tarfile.TarInfo(f"runs/{name}")
                    info.size, info.mtime, info.mode = len(blobs[name]), 0, 0o644
                    tar.addfile(info, io.BytesIO(blobs[name]))
            with (folder / "records.tar.gz").open("wb") as out:
                with gzip.GzipFile(filename="", fileobj=out, mode="wb", mtime=0) as stream:
                    stream.write(archive.getvalue())
            (folder / "summary.json").write_bytes(summary_bytes)
    except (ValueError, OSError, KeyError, subprocess.CalledProcessError, StopIteration) as error:
        result["error"] = f"{type(error).__name__}: {error}"
    result["software_sha256"] = {Path(__file__).resolve().relative_to(ROOT).as_posix(): sha(Path(__file__).read_bytes())}
    if folder:
        result["files_sha256"] = {p.name: sha(p.read_bytes()) for p in sorted(folder.iterdir()) if p.is_file()}
        (folder / "receipt.json").write_text(json.dumps(result, indent=2) + "\n")
    shown = {k: v for k, v in result.items() if k not in {"files_sha256", "software_sha256", "pairs"}}
    print(json.dumps(shown, indent=2)[:5000])
    return result["exit"]


if __name__ == "__main__":
    sys.exit(main())
