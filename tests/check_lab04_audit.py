"""Repeat the hardware session's audit of LAB04 and compare it with ours. The two sides share no code (ADR 0052).

  python -B tests/check_lab04_audit.py --python ../Fault_V2_Diamond/venv/Scripts/python.exe <hardware commit>:<audit folder> [...]

Each result file in those folders is made again with the hardware's own program, on the commit of this repository that the
file names, and must come out byte for byte. Its medians, ratios, intervals and verdicts must equal our audit.json.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
PROGRAMS = "v2/benchmarks/lab04_audit"
FORMS = {"audit.json": ("audit.py", "run"), "extension_pilot.json": ("extension.py", "pilot"),
         "extension_simulation.json": ("extension.py", "simulation"), "extension_board.json": ("extension.py", "board")}
SAME = ("base", "candidate", "model", "hop", "hops", "primary", "n_units", "n_ok", "failed_or_missing", "cycles", "median", "verdict")
ENV = os.environ | dict(OPENBLAS_NUM_THREADS="1", GIT_CONFIG_COUNT="1", GIT_CONFIG_KEY_0="safe.directory", GIT_CONFIG_VALUE_0="*")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def git(repository, *args):
    return subprocess.run(["git", "-C", str(repository), *args], env=ENV, check=True, capture_output=True).stdout


def differences(theirs, ours):
    """The comparisons in which the two sides do not agree. The intervals may differ in the last digits of a float."""
    key = lambda r: (r["base"], r["model"], r["hop"])
    a, b = {key(r): r for r in theirs}, {key(r): r for r in ours}
    close = lambda x, y: all(abs(p - q) <= 1e-12 * abs(q) for p, q in zip(x, y, strict=True))
    return sorted(k for k in a.keys() | b.keys() if k not in a or k not in b
                  or any(a[k][name] != b[k][name] for name in SAME) or not close(a[k]["ci95"], b[k]["ci95"]))


def repeat(hardware, python, commit, folder, name, work):
    """(committed bytes, record) of one result file, after the same program gave the same bytes again."""
    raw = git(hardware, "show", f"{commit}:{folder}/{name}")
    found, (program, form) = json.loads(raw), FORMS[name]
    for file in sorted({program, "audit.py"}):
        blob = git(hardware, "show", f"{commit}:{PROGRAMS}/{file}")
        require((hardware / PROGRAMS / file).read_bytes().replace(b"\r\n", b"\n") == blob, f"{file} is not the committed program")
    out = work / f"{sha(folder.encode())[:8]}-{name}"
    done = subprocess.run([str(python), "-I", "-B", str(hardware / PROGRAMS / program), form, str(ROOT), found["ecosystem_commit"],
                           *([found["run_id"]] if "run_id" in found else []), str(out)], env=ENV, capture_output=True, text=True)
    require(done.returncode == 0, f"{name}: {done.stderr[-500:]}")
    require(out.read_bytes() == raw, f"{name}: the program gives another result now")
    record = dict(hardware_commit=commit, folder=folder, sha256=sha(raw), ecosystem_commit=found["ecosystem_commit"],
                  audits=found.get("run_id") or found["pilot"], repeated_byte_for_byte=True)
    require(found.get("verdict", "PASS") == "PASS", f"{name}: the audit did not pass")
    if "comparisons" in found:
        ours = json.loads(git(ROOT, "show", f"{found['ecosystem_commit']}:evidence/{found['run_id']}/audit.json"))
        require(not (wrong := differences(found["comparisons"], ours["comparisons"])), f"{name}: the two sides differ in {wrong}")
        require(all(not r["reasons"] for r in found["comparisons"]), f"{name}: a run failed")
        record["comparisons_that_agree"] = len(found["comparisons"])
    return raw, record


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("folders", nargs="+", help="<hardware commit>:<folder>")
    parser.add_argument("--hardware", type=Path, default=ROOT.parent / "Fault_V2_Diamond/fault-v")
    parser.add_argument("--python", type=Path, default=Path(sys.executable), help="with numpy; the hardware's oracle runs in it")
    args = parser.parse_args()
    jobs = []
    for given in args.folders:
        commit, folder = given.split(":")
        commit = git(args.hardware, "rev-parse", f"{commit}^{{commit}}").decode().strip()
        names = git(args.hardware, "ls-tree", "--name-only", f"{commit}:{folder}").decode().split()
        jobs += [(commit, folder, name) for name in names if name in FORMS]
    require(jobs and len({name for *_, name in jobs}) == len(jobs), "no result file, or one kind twice")
    with tempfile.TemporaryDirectory() as tmp, ThreadPoolExecutor(2) as pool:         # each program starts up to 8 processes
        results = list(pool.map(lambda job: repeat(args.hardware.resolve(), args.python.resolve(), *job, Path(tmp)), jobs))
    folder = ROOT / "evidence" / datetime.now(timezone.utc).strftime(f"lab04-independent-audit-%Y%m%dT%H%M%SZ-{uuid4().hex[:8]}")
    folder.mkdir()
    for (*_, name), (raw, _) in zip(jobs, results):
        (folder / name).write_bytes(raw)
    audits = {name: record for (*_, name), (_, record) in zip(jobs, results)}
    # A review of a board run names that run, so that the owner's board attestation lists it (ADR 0047).
    board = {audits[name]["audits"]: dict(receipt_sha256=sha(git(ROOT, "show", "{ecosystem_commit}:evidence/{audits}/receipt.json".format(**audits[name]))))
             for name in audits if name == "extension_board.json"}
    receipt = dict(run_id=folder.name, exit=0, evidence_level="BOARD_RECORD_REVIEW" if board else "SIM", **(dict(receipts=board) if board else {}),
                   scope="the hardware session's audit of the archived traces, repeated here byte for byte; nothing was simulated again",
                   auditor="Claude session of the hardware repository, an AI tool", audits=audits,
                   software_sha256={"tests/check_lab04_audit.py": sha(Path(__file__).read_bytes())},
                   files_sha256={p.name: sha(p.read_bytes()) for p in sorted(folder.iterdir())})
    (folder / "receipt.json").write_text(json.dumps(receipt, indent=1), encoding="utf8")
    print(folder.name)
    for name, record in receipt["audits"].items():
        agree = f", {record['comparisons_that_agree']} comparisons agree" if "comparisons_that_agree" in record else ""
        print(f"  {name}: {record['audits']}, same bytes again{agree}")


if __name__ == "__main__":
    main()
