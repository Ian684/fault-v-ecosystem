"""LAB04 extension, first part: B0, B1 and B2, the three ways to run a network on the 1.0 chip, on the ECG cells of LAB04.

B0 is plain RV32I, B1 uses the custom instructions and B2 also the DOT4 engine (hardware ADR-0027). LAB04 itself compares
B3, B4 and B5 with the 2.0 chip (B10) and does not need them, so nothing here changes a gate. Cells, patients, samples,
B10 records, checks and statistics are those of contracts/lab04_registration.json; contracts/lab04_extension.json fixes
what is added. docs/adr/0057-lab04-own-cores-and-board.md explains both.

In WSL:
  python3 -B tests/run_lab04_own.py --pilot          only noise and the tune fold: the thresholds of B2, exact results, the
                                                     same trace as the testbench of the 1.0 chip
  python3 -B tests/run_lab04_own.py --run            the 30 registered patients; B3, B4 and B5 run once more, in the shell, and
                                                     must give the trace of the registered LAB04 run. The board repeats all 720
  python3 -B tests/run_lab04_own.py --verify evidence/<run id>
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import platform
import runpy
import statistics
import subprocess
import sys
import tarfile
import tempfile
import time
from uuid import uuid4

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))
from lab04_checks import check, ports, reject, require  # noqa: E402
import lab04_registered as lab  # noqa: E402
import lab04_shell as shells  # noqa: E402
import run_lab04_ecg as pilot  # noqa: E402
import run_lab04_registered as registered  # noqa: E402
from run_lab04 import FREEZE, sha  # noqa: E402

CORES = ("B0", "B1", "B2")
AGAIN = ("B5", "B4", "B3")                             # the registered cores of LAB04, fastest first
THRESHOLDS = ("1,1,1", "0,0,0", "0,1,1", "1,0,1", "1,1,0", "8,8,8", "16,16,16", "32,32,32")   # hardware ADR-0028 §2.5
SHORT = 4                                              # hops of B0 on the old testbench, which needs 37 minutes for all
LIMIT = 4_000_000_000                                  # clocks; the longest run needs about 0.6 billion
SCRIPTS = [ROOT / p for p in ("tests/run_lab04_own.py", "tests/lab04_shell.py", "tests/lab04_board/host.py", "tests/lab04_board/shell.sv",
                              "tests/lab04_board/harness.cpp", "tests/run_lab04_registered.py", "tests/lab04_registered.py",
                              "tests/lab04_checks.py", "tests/run_lab04.py", "tests/run_lab04_ecg.py",
                              "packages/fault-lab/int8_reference.py", "packages/fault-lab/paired_stats.py")]


def flags(levels):
    return [f"-DB2_L{name}={value}" for name, value in zip("12F", levels.split(","))]


def generate(work, model, hop, hops):
    """The model tables for one cell, as the pilot of LAB04 makes them."""
    folder = work / f"{model}_{hop}_{hops}"
    folder.mkdir()
    (folder / "model.json").write_text(json.dumps(pilot.model(model)))
    np.save(folder / "x.npy", np.zeros(hops * hop, np.int8))
    gen = runpy.run_path(str(work / "gen.py"))
    gen["main"](str(folder / "model.json"), str(folder / "x.npy"), hops, hop, str(folder / "model_fw.h"), str(folder / "x_stream.c"))
    gen["emit_b1"](pilot.model(model), folder / "model_b1.h")
    return dict(model=model, hop=hop, hops=hops)


def quietly(function, *args):
    keep, sys.stdout = sys.stdout, open(os.devnull, "w")
    try:
        return function(*args)
    finally:
        sys.stdout.close()
        sys.stdout = keep


def fits(work, item, config):
    folder = work / f"{item['model']}_{item['hop']}_{item['hops']}"
    extra = flags("0,1,1") if config == "B2" else []
    return shells.link(work, folder, config, folder / "x_stream.c", folder / f"{config}.elf", extra) is not None


# ----- the testbench of the 1.0 chip, with the SRAM model of the chip
def build_bench(work):
    folder = work / "final/design/rtl"
    packages = [folder / "fault_v_pkg.sv", folder / "a_stream_pkg.sv"]
    rtl = sorted(p for p in folder.glob("*.sv") if p not in packages)
    done = subprocess.run(["nice", "-n", "15", "verilator", "--binary", "-j", "4", "--timing", "-Wno-fatal", "--top-module", "tb_fw",
                           "--Mdir", "bench10", "-o", "sim", *registered.FAST.replace("-CFLAGS -O3", "").split(), "-CFLAGS", "-O3",
                           *map(str, packages), *map(str, rtl), "model.v", "fv2_perf.sv", "tb_fw.sv"],
                          cwd=work, capture_output=True, text=True)
    require(done.returncode == 0, done.stderr[-2000:])
    return done.stdout + done.stderr


def bench(work, config, item, x, name, extra):
    """One run on the old testbench. Returns the lines of its log that count."""
    run = work / f"bench_{name}"
    run.mkdir()
    made = shells.image(work, run, config, item, x, extra)
    (run / "text.hex").write_text("".join(f"{w:08x}\n" for w in made["text"][:made["code_words"]]))
    (run / "data.hex").write_text("".join(f"{w:08x}\n" for w in made["data"][:made["data_words"]]))
    (run / "fw_args.txt").write_text(f"text.hex data.hex 0 0 {made['code_words']} 200000000\n")
    done = subprocess.run(["nice", "-n", "15", work / "bench10/sim", f"+bss={made['bss_end']:08x}", f"+last={made['last']:08x}"],
                          cwd=run, capture_output=True, text=True, timeout=1500)
    require(done.returncode == 0, f"{name}: {done.stdout[-400:]}{done.stderr[-400:]}")
    return "".join(s + "\n" for s in done.stdout.splitlines() if s.startswith(("PORT", "HALT", "STACK", "TIMEOUT")))


def same_run(shell_log, bench_log):
    """Every status write in the same cycle with the same word, the same end and the same stack."""
    a, b = ([line.split() for line in log.splitlines()] for log in (shell_log, bench_log))
    port = [[(r[1], r[3]) for r in rows if r[0] == "PORT"] for rows in (a, b)]
    rest = [[r[1:3] for r in rows if r[0] in ("HALT", "STACK")] for rows in (a, b)]
    return len(port[0]) > 0 and port[0] == port[1] and rest[0] == rest[1] and "TIMEOUT" not in shell_log + bench_log


def warm_median(log, want):
    return statistics.median(check(ports(log), want)[pilot.WARMUP:])


# ----- pilot
def run_pilot(folder, jobs):
    reg, digest, _ = lab.registration(approved=False)
    receipt = json.loads((folder / "receipt.json").read_bytes()) | dict(lab04_registration_sha256=digest)
    logs, runs = {}, {}
    with tempfile.TemporaryDirectory(prefix="lab04-own-") as tmp, ThreadPoolExecutor(jobs) as pool:
        work = Path(tmp)
        shells.stage(work)
        (folder / "build.log").write_text(shells.build(work, ("soc10",)) + build_bench(work), encoding="utf8")
        items = [quietly(generate, work, *cell) for cell in reg["cells"]]
        for item in items:
            require(all(fits(work, item, c) for c in CORES), f"{item}: the registered hops do not fit")
            if (item["hops"] + 1) * item["hop"] <= pilot.RECORD:
                more = quietly(generate, work, item["model"], item["hop"], item["hops"] + 1)
                item["largest"] = not any(fits(work, more, c) for c in CORES)
        print("the registered hops fit:", items, flush=True)

        def run(name, config, item, kind, levels):
            extra = flags(levels) if levels else []
            x = pilot.stream(kind, item["model"], item["hops"] * item["hop"])
            runs[name], logs[name] = shells.simulate(work, config, item, x, name, LIMIT, extra)
            return name
        tune = [(f"B2_{i['model']}_{i['hop']}_tune_{t.replace(',', '-')}", "B2", i, "tune", t) for i in items for t in THRESHOLDS]
        list(pool.map(lambda job: run(*job), tune))
        choice = choose(items, logs)
        print("thresholds of B2:", choice, flush=True)
        both = [(f"{c}_{i['model']}_{i['hop']}_{k}", c, i, k, choice[f"{i['model']}_{i['hop']}"] if c == "B2" else None)
                for c in CORES for i in items for k in ("noise", "tune")]
        list(pool.map(lambda job: run(*job), both))
        print("exact runs done", flush=True)
        short = [quietly(generate, work, i["model"], i["hop"], SHORT) for i in items]

        def old(job):
            config, item, whole = job
            levels = choice[f"{item['model']}_{item['hop']}"] if config == "B2" else None
            name = f"{config}_{item['model']}_{item['hop']}_tune"
            if not whole:
                name += "_short"
                run(name, config, item, "tune", levels)
            x = pilot.stream("tune", item["model"], item["hops"] * item["hop"])
            logs[f"bench_{name}"] = bench(work, config, item, x, name, flags(levels) if levels else [])
        list(pool.map(old, [("B0", i, False) for i in short] + [(c, i, True) for c in ("B1", "B2") for i in items]))
    pilot.pack(folder, logs)
    (folder / "audit.json").write_text(json.dumps(audit_pilot(items, logs), indent=1), encoding="utf8")
    receipt.update(exit=0, runs=dict(sorted(runs.items())), cells=items)
    return receipt


def choose(items, logs):
    """The fastest candidate on the tune fold; the earlier one wins a tie (ADR-0028 §2.5)."""
    choice = {}
    for i in items:
        cell = f"{i['model']}_{i['hop']}"
        want = pilot.expected(i["model"], pilot.stream("tune", i["model"], i["hops"] * i["hop"]), i["hop"])
        speed = [warm_median(logs[f"B2_{cell}_tune_{t.replace(',', '-')}"], want) for t in THRESHOLDS]
        choice[cell] = THRESHOLDS[speed.index(min(speed))]
    return choice


def audit_pilot(items, logs):
    rows, compared = [], []
    choice = choose(items, logs)
    for i in items:
        cell = f"{i['model']}_{i['hop']}"
        for kind in ("noise", "tune"):
            want = pilot.expected(i["model"], pilot.stream(kind, i["model"], i["hops"] * i["hop"]), i["hop"])
            for core in CORES:
                row = registered.measured("B3", dict(status="OK", log=logs[f"{core}_{cell}_{kind}"]), want)   # same chip, same end
                require(row["exact"], f"{core} {cell} {kind}: {row.get('reason')}")
                warm = row["values"][pilot.WARMUP:]
                rows.append(dict(core=core, model=i["model"], hop=i["hop"], stream=kind, hops=i["hops"], median=statistics.median(warm),
                                 low=min(warm), high=max(warm), cycles=int(logs[f"{core}_{cell}_{kind}"].split("cycles=")[1].split()[0])))
        for core in CORES:
            name = f"{core}_{cell}_tune" + ("_short" if core == "B0" else "")
            require(same_run(logs[name], logs["bench_" + name]), f"{name}: the shell and the testbench of the chip differ")
            first, rest = logs[name].split("\n", 1)
            tag, cycle, ns, word = first.split()
            for changed in (f"{tag} {int(cycle) + 1} {ns} {word}", f"{tag} {cycle} {ns} {int(word, 16) ^ 1:08x}"):
                require(not same_run(changed + "\n" + rest, logs["bench_" + name]), "a changed trace passes the comparison")
            compared.append(dict(run=name, events=logs[name].count("PORT ")))
    return dict(thresholds=choice, runs=rows, exact_hops=sum(r["hops"] for r in rows), same_as_the_testbench=compared)


# ----- the registered patients
def extension():
    """The contract of the extension; it must be committed and nothing that it locks may have changed."""
    path = ROOT / "contracts/lab04_extension.json"
    raw = path.read_bytes()
    reg, digest = json.loads(raw), sha(raw)
    base, base_digest, _ = lab.registration()
    require(reg["lab04_registration_sha256"] == base_digest, "another LAB04 registration")
    for name, pin in reg["locked_files"].items():
        require(sha((ROOT / name).read_bytes()) == pin, f"{name} changed after the registration")
    committed = subprocess.run(["git", "-c", "safe.directory=*", "-C", str(ROOT), "show", "HEAD:contracts/lab04_extension.json"],
                               capture_output=True).stdout
    require(committed == raw, "the contract is not committed")
    return reg, base, digest


def registered_traces(digest):
    """The traces of B3, B4 and B5 from the one complete run of the LAB04 registration."""
    runs = [p.parent for p in (ROOT / "evidence").glob("lab04-registered-*/receipt.json")
            if [json.loads(p.read_bytes())[k] for k in ("exit", "registration_sha256")] == [0, digest]]
    require(len(runs) == 1, f"{len(runs)} complete runs of the LAB04 registration")
    receipt = json.loads((runs[0] / "receipt.json").read_bytes())
    require(receipt["files"]["traces.tar.gz"] == sha((runs[0] / "traces.tar.gz").read_bytes()), "the traces of the LAB04 run changed")
    with tarfile.open(runs[0] / "traces.tar.gz") as tar:
        return {m.name.removesuffix(".log"): tar.extractfile(m).read().decode() for m in tar if not m.name.endswith("_tune.log")}


def simulate_all(work, done, reg, base, streams, pool):
    items = {f"{m}_{hop}": quietly(generate, work, m, hop, hops) for m, hop, hops in base["cells"]}

    def one(job):
        core, cell, unit = job
        key, item = f"{core}_{cell}_{unit}", items[cell]
        path = done / f"{key}.json"
        if not path.exists():
            extra = flags(reg["b2_thresholds"][cell]) if core == "B2" else []
            x = streams[unit, item["model"]][:item["hops"] * item["hop"]]
            try:
                info, log = shells.simulate(work, core, item, x, key, LIMIT, extra)
                row = dict(status="OK", **info, log=log)
            except (ValueError, RuntimeError, subprocess.CalledProcessError) as error:
                row = dict(status="ERROR", reason=str(error)[-600:], log="")
            path.with_suffix(".tmp").write_text(json.dumps(row), encoding="utf8")
            path.with_suffix(".tmp").replace(path)
        return key, json.loads(path.read_text(encoding="utf8"))
    work_list = [(core, cell, unit) for core in (*AGAIN, *reg["cores"]) for cell in items for unit in base["units"]]
    return dict(pool.map(one, work_list))


def audit(reg, base, rows, streams, b10):
    """The comparisons of the contract with the reference, the B10 records and the statistics of LAB04."""
    report, options = [], base["statistics"]
    old = registered_traces(reg["lab04_registration_sha256"])
    require(len(old) == len(AGAIN) * len(base["cells"]) * len(base["units"]), "the registered run of LAB04 is incomplete")
    differ = sorted(key for key, log in old.items() if not same_run(rows[key]["log"], log))
    for model, hop, hops in base["cells"]:
        want = {u: pilot.expected(model, streams[u, model][:hops * hop], hop) for u in base["units"]}
        candidate = {u: b10[model, hop, u] for u in base["units"]}
        for unit, r in candidate.items():
            require(r["cls"][:hops] == [w["cls"] for w in want[unit]], f"{model} {hop} {unit}: the two references disagree")
        candidate = {u: dict(status=r["status"], exact=r["exact"], values=r["l2"]) for u, r in candidate.items()}
        for core in reg["cores"]:
            mine = {u: registered.measured("B3", rows[f"{core}_{model}_{hop}_{u}"], want[u]) for u in base["units"]}
            result = lab.compare(mine, candidate, base["units"], hops, **options)
            medians = {u: [statistics.median(side[u]["values"][options["warmup"]:hops]) for side in (mine, candidate)]
                       for u in base["units"] if u not in result["failed_or_missing"]}
            report.append(dict(base=core, candidate="B10", model=model, hop=hop, hops=hops, **result,
                               primary=[core, model, hop] == reg["primary"], cycles=medians,
                               reasons={u: r["reason"] for u, r in mine.items() if "reason" in r}))
    return dict(comparisons=report, repeated_runs=len(old), repeated_runs_that_differ=differ,
                complete=not differ and all(r["verdict"] not in ("INCOMPLETE", "LIMITED") for r in report),
                exact_hops=sum(r["n_ok"] * r["hops"] for r in report))


def run_registered(folder, jobs):
    reg, base, digest = extension()
    done = Path.home() / ".cache/fault-v-lab04-own" / digest[:16]       # the finished simulations, also of a run that crashed
    done.mkdir(parents=True, exist_ok=True)
    receipt = json.loads((folder / "receipt.json").read_bytes()) | dict(
        extension_sha256=digest, lab04_registration_sha256=reg["lab04_registration_sha256"], test_fold_opened=True,
        simulations_from_an_earlier_start=len(list(done.glob("*.json"))))
    streams, b10 = registered.test_streams(base), registered.b10_records(base)
    with tempfile.TemporaryDirectory(prefix="lab04-own-") as tmp, ThreadPoolExecutor(jobs) as pool:
        work = Path(tmp)
        shells.stage(work)
        (folder / "build.log").write_text(shells.build(work), encoding="utf8")
        rows = simulate_all(work, done, reg, base, streams, pool)
    pilot.pack(folder, {key: row["log"] for key, row in rows.items()})
    (folder / "runs.json").write_text(json.dumps({key: {k: v for k, v in row.items() if k != "log"} for key, row in sorted(rows.items())},
                                                 indent=1), encoding="utf8")
    result = audit(reg, base, rows, streams, b10)
    (folder / "audit.json").write_text(json.dumps(result, indent=1), encoding="utf8")
    return receipt | dict(exit=0 if result["complete"] else 1)


def verify(folder):
    receipt = json.loads((folder / "receipt.json").read_bytes())
    require(receipt["run_id"] == folder.name and receipt["files"] == {p.name: sha(p.read_bytes()) for p in folder.iterdir()
                                                                      if p.name != "receipt.json"}, "receipt or file hashes")
    with tarfile.open(folder / "traces.tar.gz") as tar:
        logs = {m.name.removesuffix(".log"): tar.extractfile(m).read().decode() for m in tar}
    want = json.loads((folder / "audit.json").read_bytes())
    if receipt["part"] == "pilot":
        require(audit_pilot(receipt["cells"], logs) == want, "the audit gives another result")
        print(f"Verified: {want['exact_hops']} exact hops, thresholds {want['thresholds']}, "
              f"{len(want['same_as_the_testbench'])} runs equal to the testbench of the chip.")
        return
    reg, base, digest = extension()
    require(receipt["extension_sha256"] == digest, "another contract")
    rows = {key: row | dict(log=logs[key]) for key, row in json.loads((folder / "runs.json").read_bytes()).items()}
    result = audit(reg, base, rows, registered.test_streams(base), registered.b10_records(base))
    require(result == want, "the audit gives another result")
    registered.show(result)
    print(f"Verified {len(rows)} simulations and {result['exact_hops']} exact hops of B0 to B2; {result['repeated_runs']} runs of B3 to "
          f"B5 repeated, {len(result['repeated_runs_that_differ'])} differ from the registered run; complete: {result['complete']}.")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--pilot", action="store_true")
    action.add_argument("--run", action="store_true")
    action.add_argument("--verify", type=Path)
    parser.add_argument("--jobs", type=int, default=6)
    args = parser.parse_args()
    if args.verify:
        return verify(args.verify)
    part = "pilot" if args.pilot else "run"
    if args.run:
        extension()                                                     # refuse before a folder exists
    folder = ROOT / "evidence" / datetime.now(timezone.utc).strftime(f"lab04-own-{part}-%Y%m%dT%H%M%SZ-{uuid4().hex[:8]}")
    folder.mkdir()
    receipt = dict(run_id=folder.name, part=part, exit=1, evidence_level="SIM", gate_credit=False, test_fold_opened=False,
                   hardware=dict(firmware=FREEZE, models=pilot.ECG_COMMIT), scripts={p.name: sha(p.read_bytes()) for p in SCRIPTS},
                   python=platform.python_version(), numpy=np.__version__)
    (folder / "receipt.json").write_text(json.dumps(receipt, indent=1), encoding="utf8")
    print(folder, flush=True)
    start = time.monotonic()
    try:
        receipt = (run_pilot if args.pilot else run_registered)(folder, args.jobs)
    finally:
        receipt["seconds"] = round(time.monotonic() - start)
        receipt["files"] = {p.name: sha(p.read_bytes()) for p in folder.iterdir() if p.name != "receipt.json"}
        (folder / "receipt.json").write_text(json.dumps(receipt, indent=1), encoding="utf8")
    verify(folder)
    return receipt["exit"]


if __name__ == "__main__":
    sys.exit(main())
