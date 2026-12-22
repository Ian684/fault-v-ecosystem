"""LAB04, registered run: B3, B4 and B5 on the 30 ECG test patients of G10b, paired with the frozen B10 records.

contracts/lab04_registration.json fixes cells, units, hops, statistics, tools and scripts. docs/adr/0052 explains it. Test
data is opened only after the owner approved exactly that file, and after every cell repeated the pilot's trace on the tune
fold. Every simulation gets a record, also one that fails or runs out of time, and a finished one is never repeated: after a
crash the same command goes on with the missing ones.

  wsl -d Ubuntu-D -u anton --cd /mnt/e/Codex/fault-v-ecosystem --exec python3 -B tests/run_lab04_registered.py --rehearse
  ... python3 -B tests/run_lab04_registered.py --run
  ... python3 -B tests/run_lab04_registered.py --verify evidence/<run id>

The rehearsal uses the tune fold only, needs no approval and writes no evidence.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import functools
import io
import json
import os
from pathlib import Path
import platform
import runpy
import shutil
import statistics
import subprocess
import sys
import tarfile
import tempfile
from uuid import uuid4

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))
from lab04_checks import check, ports, reject, require  # noqa: E402
import lab04_registered as lab  # noqa: E402
import run_lab04_ecg as pilot  # noqa: E402
from run_lab04 import EXTERNAL, blob, sha  # noqa: E402

pilot.model = functools.cache(pilot.model)                      # it asks git each time
TEST = pilot.TUNE.parent / "test"
FAST = "-O3 --x-assign fast --x-initial fast -CFLAGS -O3"       # the gate shows that the traces stay the same


# ----- inputs
def test_streams(reg):
    """The registered patients. This is the only place that opens the test fold."""
    raw = blob(reg["units_manifest"]["path"], pilot.ECG_COMMIT)
    require(sha(raw) == reg["units_manifest"]["sha256"], "the manifest of the test streams changed")
    manifest = json.loads(raw)
    require(manifest["units"] == reg["units"], "the registered patients differ from the manifest")
    streams = {}
    for unit in reg["units"]:
        for model in reg["models"]:
            data = (TEST / model / f"{unit}.npy").read_bytes()
            require(sha(data) == manifest["files"][f"{model}/{unit}.npy"], f"{model} {unit}: other samples than B10 had")
            streams[unit, model] = np.load(io.BytesIO(data), allow_pickle=False)
    return streams


def b10_records(reg):
    """The frozen B10 records from our archive, each checked against the hash list in the hardware repository."""
    raw, archive = blob(reg["b10_hashes"]["path"], pilot.ECG_COMMIT), ROOT / reg["b10_records"]["path"]
    require(sha(raw) == reg["b10_hashes"]["sha256"] and sha(archive.read_bytes()) == reg["b10_records"]["sha256"],
            "the B10 records changed")
    pins = {name.lstrip("*"): digest for digest, name in (line.split() for line in raw.decode().splitlines())}
    manifest, records = json.loads(blob(reg["units_manifest"]["path"], pilot.ECG_COMMIT)), {}
    with tarfile.open(archive) as tar:
        for member in tar:
            data, name = tar.extractfile(member).read(), Path(member.name).name
            require(sha(data) == pins[name], f"{name} differs from the hardware's hash list")
            r = json.loads(data)
            if r["config"] == reg["candidate"]:
                require(r["stream_sha256"] == manifest["files"][f"{r['model']}/{r['unit']}.npy"], f"{name}: other samples")
                records[r["model"], r["hop"], r["unit"]] = r
    return records


# ----- simulation
def build(work, reg, pool):
    """Stage and compile everything. The registered number of hops must be the largest one that fits."""
    pilot.stage(work)
    process = subprocess.Popen(["nice", "-n", "15", "bash", ROOT / "tests/lab04_ecg_build.sh", work], text=True,
                               env=os.environ | {"VERILATOR_FLAGS": FAST}, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    gen = runpy.run_path(str(work / "gen.py"))
    quiet, sys.stdout = sys.stdout, open(os.devnull, "w")               # the generator prints one line per image
    try:
        items = list(pool.map(lambda c: pilot.cell(work, gen, *c[:2]), reg["cells"]))
    finally:
        sys.stdout = quiet
    log = process.communicate()[0]
    require(process.returncode == 0, "Verilator build failed:\n" + log[-1500:])
    require([[c["model"], c["hop"], c["hops"]] for c in items] == reg["cells"], f"other hops than registered: {items}")
    require(log.splitlines()[:2] == reg["tools"], f"other tools than registered: {log.splitlines()[:2]}")
    return items, log


def simulate(work, done, core, item, unit):
    key = f"{core}_{item['model']}_{item['hop']}_{unit}"
    path = done / f"{key}.json"
    if not path.exists():
        try:
            _, info, log = pilot.simulate(work, core, item, unit)
            row = dict(status="OK", **info, log=log)
        except subprocess.TimeoutExpired as error:
            row = dict(status="TIMEOUT", reason=f"stopped after {error.timeout} s", log="")
        except (ValueError, subprocess.CalledProcessError) as error:
            row = dict(status="ERROR", reason=str(error)[-600:], log="")
        path.with_suffix(".tmp").write_text(json.dumps(row), encoding="utf8")
        path.with_suffix(".tmp").replace(path)
    return key, json.loads(path.read_text(encoding="utf8"))


def simulations(work, done, reg, items, units, pool, cores=None):
    jobs = sorted(((core, item, unit) for core in cores or reg["cores"] for item in items for unit in units),
                  key=lambda job: (job[0], -job[1]["hops"]))            # slowest first
    return dict(pool.map(lambda job: simulate(work, done, *job), jobs))


def gate(reg, rows):
    """Every cell must repeat the pilot's trace of the tune fold cycle by cycle. The pilot compared its traces with the
    reference, so this also shows that the simulators of this run are the same ones."""
    with tarfile.open(ROOT / "evidence" / reg["pilot"] / "traces.tar.gz") as tar:
        recorded = {m.name.removesuffix(".log"): tar.extractfile(m).read().decode() for m in tar}
    require(len(rows) == len(reg["cells"]) * len(reg["cores"]), "the gate is incomplete")
    require(all(row["log"] == recorded[key] for key, row in rows.items()), "a trace of the tune fold differs from the pilot's")


# ----- results
def measured(core, row, want):
    """One simulation for the statistics. Whatever is not clean and exact stays in as a failed unit."""
    if row["status"] != "OK":
        return dict(status=row["status"], exact=False, values=[], reason=row["reason"])
    log = row["log"]
    try:
        halt = {"B3": "cause=9", "B4": "trap=1", "B5": "done=1"}[core]
        require(f"HALT {halt} status=1 " in log and "TIMEOUT" not in log and (core == "B3" or "bad_access=0" in log),
                "the program did not finish cleanly")
        events = ports(log)
        cycles = check(events, want)
        bss_end, low = (int(v, 16) for v in log.split("STACK ")[1].split()[:2])
        require(bss_end < low < pilot.RAM_END, "the stack reached the data")
    except ValueError as error:
        return dict(status="OK", exact=False, values=[], reason=str(error))
    for index, field in ((0, 2), (1, 0), (2, 1), (2, 2), (len(want[0]["logits"]) + 2, 2)):      # negative controls
        changed = [list(event) for event in events]
        changed[index][field] ^= 1
        reject(check, [tuple(event) for event in changed], want)
    reject(check, events[1:], want)
    return dict(status="OK", exact=True, values=cycles)


def audit(reg, rows, streams, b10):
    """Every registered comparison, from the traces, our own reference, and the frozen B10 records."""
    report, options = [], reg["statistics"]
    for model, hop, hops in reg["cells"]:
        want = {u: pilot.expected(model, streams[u, model][:hops * hop], hop) for u in reg["units"]}
        candidate = {u: b10[model, hop, u] for u in reg["units"]}
        for unit, r in candidate.items():
            require(r["cls"][:hops] == [w["cls"] for w in want[unit]], f"{model} {hop} {unit}: the two references disagree")
        candidate = {u: dict(status=r["status"], exact=r["exact"], values=r["l2"]) for u, r in candidate.items()}
        for core in reg["cores"]:
            base = {u: measured(core, rows[f"{core}_{model}_{hop}_{u}"], want[u]) for u in reg["units"]}
            result = lab.compare(base, candidate, reg["units"], hops, **options)
            medians = {u: [statistics.median(side[u]["values"][options["warmup"]:hops]) for side in (base, candidate)]
                       for u in reg["units"] if u not in result["failed_or_missing"]}
            report.append(dict(base=core, candidate=reg["candidate"], model=model, hop=hop, hops=hops, **result,
                               primary=[core, model, hop] == reg["primary"], cycles=medians,
                               reasons={u: r["reason"] for u, r in base.items() if "reason" in r}))
    return dict(comparisons=report, complete=all(r["verdict"] not in ("INCOMPLETE", "LIMITED") for r in report),
                exact_hops=sum(len(reg["units"]) - len(r["failed_or_missing"]) for r in report for _ in range(r["hops"])))


def show(result):
    for r in result["comparisons"]:
        interval = "[{:.3f}, {:.3f}]".format(*r["ci95"]) if "ci95" in r else "-"
        print(f"{r['base']} / {r['candidate']} {r['model']} hop {r['hop']}: {r.get('median', 0):.3f} {interval} "
              f"{r['n_ok']}/{r['n_units']} {r['verdict']}{' (primary)' if r['primary'] else ''}")


# ----- commands
def rehearse(reg, jobs):
    """The whole procedure on the tune fold: the gate, then two pieces of its stream as units, with made-up B10 records."""
    reg = reg | {"units": ["piece0", "piece1"]}
    whole = {model: pilot.stream("tune", model, None) for model in reg["models"]}
    streams = {(f"piece{i}", m): x[i * pilot.RECORD:(i + 1) * pilot.RECORD] for m, x in whole.items() for i in (0, 1)}
    with tempfile.TemporaryDirectory(prefix="lab04-") as tmp, ThreadPoolExecutor(jobs) as pool:
        work, done = Path(tmp) / "work", Path(tmp) / "done"
        work.mkdir(), done.mkdir()
        items, _ = build(work, reg, pool)
        print("built", flush=True)
        gate(reg, simulations(work, done, reg, items, ["tune"], pool))
        print("gate passed: every trace of the tune fold equals the pilot's", flush=True)
        pilot.stream = lambda unit, model, samples: streams[unit, model][:samples]
        rows = simulations(work, done, reg, items, reg["units"], pool, ["B4", "B5"])
    b10 = {(m, hop, u): dict(status="OK", exact=True, l2=[10_000] * hops,
                             cls=[w["cls"] for w in pilot.expected(m, streams[u, m][:hops * hop], hop)])
           for m, hop, hops in reg["cells"] for u in reg["units"]}
    show(audit(reg | {"cores": {c: reg["cores"][c] for c in ("B4", "B5")}}, rows, streams, b10))


def run(reg, digest, approval, jobs):
    folder = ROOT / "evidence" / datetime.now(timezone.utc).strftime(f"lab04-registered-%Y%m%dT%H%M%SZ-{uuid4().hex[:8]}")
    folder.mkdir()
    done = Path.home() / ".cache/fault-v-lab04" / digest[:16]           # the finished simulations, also of a run that crashed
    done.mkdir(parents=True, exist_ok=True)
    receipt = dict(run_id=folder.name, exit=1, evidence_level="SIM", registration_sha256=digest, owner_approval=approval,
                   test_fold_opened=False, simulations_from_an_earlier_start=len(list(done.glob("*.json"))),
                   python=platform.python_version(), numpy=np.__version__)
    print(folder, flush=True)
    try:
        b10 = b10_records(reg)
        with tempfile.TemporaryDirectory(prefix="lab04-") as tmp, ThreadPoolExecutor(jobs) as pool:
            work = Path(tmp)
            items, log = build(work, reg, pool)
            (folder / "build.log").write_text(log, encoding="utf8")
            tune = simulations(work, done, reg, items, ["tune"], pool)
            gate(reg, tune)
            print("gate passed, opening the test fold", flush=True)
            receipt["test_fold_opened"] = True
            streams = test_streams(reg)
            pilot.stream = lambda unit, model, samples: streams[unit, model][:samples]
            rows = simulations(work, done, reg, items, reg["units"], pool)
        pilot.pack(folder, {key: row["log"] for key, row in (tune | rows).items()})
        runs = {key: {k: v for k, v in row.items() if k != "log"} for key, row in sorted((tune | rows).items())}
        (folder / "runs.json").write_text(json.dumps(runs, indent=1), encoding="utf8")
        result = audit(reg, rows, streams, b10)
        (folder / "audit.json").write_text(json.dumps(result, indent=1), encoding="utf8")
        receipt["exit"] = 0 if result["complete"] else 1
    finally:
        receipt["files"] = {p.name: sha(p.read_bytes()) for p in folder.iterdir()}
        (folder / "receipt.json").write_text(json.dumps(receipt, indent=1), encoding="utf8")
    verify(reg, digest, folder)
    shutil.rmtree(done)
    return receipt["exit"]


def verify(reg, digest, folder):
    receipt = json.loads((folder / "receipt.json").read_bytes())
    require(receipt["run_id"] == folder.name and receipt["registration_sha256"] == digest, "receipt")
    require(receipt["files"] == {p.name: sha(p.read_bytes()) for p in folder.iterdir() if p.name != "receipt.json"}, "file hashes")
    rows = json.loads((folder / "runs.json").read_bytes())
    with tarfile.open(folder / "traces.tar.gz") as tar:
        for member in tar:
            rows[member.name.removesuffix(".log")]["log"] = tar.extractfile(member).read().decode()
    gate(reg, {key: rows.pop(key) for key in [key for key in rows if key.endswith("_tune")]})
    result = audit(reg, rows, test_streams(reg), b10_records(reg))
    require(result == json.loads((folder / "audit.json").read_bytes()), "the audit gives another result")
    show(result)
    print(f"Verified {len(rows)} simulations and {result['exact_hops']} exact hops; complete: {result['complete']}.")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--rehearse", action="store_true")
    action.add_argument("--run", action="store_true")
    action.add_argument("--verify", type=Path)
    parser.add_argument("--jobs", type=int, default=3)
    args = parser.parse_args()
    reg, digest, approval = lab.registration(approved=not args.rehearse)
    require(reg["external"] == EXTERNAL and {c: v["flags"] for c, v in reg["cores"].items()} == pilot.CORES,
            "other external cores or flags than registered")
    require({m: sha(blob(p, pilot.ECG_COMMIT)) for m, p in pilot.MODELS.items()} == reg["models"], "other models than registered")
    if args.rehearse:
        return rehearse(reg, args.jobs)
    return verify(reg, digest, args.verify) if args.verify else run(reg, digest, approval, args.jobs)


if __name__ == "__main__":
    sys.exit(main())
