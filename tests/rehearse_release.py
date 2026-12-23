"""Rehearse the last release steps (ADR 0047) on a throwaway clone. The result is a test, never release evidence.

The clone of HEAD gets assumed PASS rows and answers marked REHEARSAL. The owner's real approval of the form is used.
The real attestation, candidate decision and packaging programs then run inside the clone, followed by controls that
must take the candidate status away again. Nothing is written to this repository's ledger, contracts or evidence.

Run it inside WSL: the clone holds over 11,000 small files, which Windows creates very slowly (about 20 s on ext4).

  wsl -d Ubuntu-D -u anton --exec python3 -B tests/rehearse_release.py --spec /mnt/c/.../SPEC.md
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
import csv
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
TARGET = ["--target", "fv1-asic-core"]
MARK = "REHEARSAL, not an owner statement and not evidence"
# The repository may belong to another user as seen from WSL; the setting applies to these commands only.
ENV = {**os.environ, "PYTHONUTF8": "1", "GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "safe.directory",
       "GIT_CONFIG_VALUE_0": "*"}


def sha(raw):
    return sha256(raw).hexdigest()


def run(command, cwd, *, ok=(0,), data=None, timeout=300):
    done = subprocess.run([str(part) for part in command], cwd=cwd, input=data, capture_output=True, timeout=timeout,
                          env=ENV)
    if done.returncode not in ok:
        raise RuntimeError(f"{command[:6]} exited {done.returncode}: {done.stderr.decode('utf-8', 'replace')[-800:]}")
    return done.stdout.decode("utf-8")


def read_ledger(clone):
    with (clone / "docs/acceptance/ACCEPTANCE.csv").open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def write_ledger(clone, rows):
    with (clone / "docs/acceptance/ACCEPTANCE.csv").open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def real_state():
    """What a rehearsal must never change here."""
    files = [ROOT / "docs/acceptance/ACCEPTANCE.csv", *sorted((ROOT / "contracts").glob("*.json"))]
    return {path.name: sha(path.read_bytes()) for path in files}, sorted(os.listdir(ROOT / "evidence"))


def make_clone(clone):
    run(["git", "clone", "--quiet", "--shared", "--no-checkout", ROOT, clone], ROOT)
    with (ROOT / "docs/acceptance/ACCEPTANCE.csv").open(encoding="utf-8", newline="") as stream:
        cited = {run_id for row in csv.DictReader(stream) for run_id in row["evidence_ids"].split()}
    lock = json.loads((ROOT / "contracts/h2_identity.lock.json").read_bytes())
    behind = {run_id for name in cited if name.startswith("k7-v2-board-reaudit-")   # board runs that a re-audit read
              for run_id in json.loads((ROOT / "evidence" / name / "receipt.json").read_bytes())["receipts"]}
    approvals = {path.name for path in (ROOT / "evidence").glob("owner-approval-*-attestation-format")}
    folders = ["contracts", "docs", "examples", "packages", "tests",
               *(f"evidence/{name}" for name in sorted(cited | behind | approvals | {lock["audit_run_id"]}))]
    run(["git", "sparse-checkout", "set", "--cone", "--stdin"], clone, data="\n".join(folders).encode())
    run(["git", "checkout", "--quiet", "--detach", "HEAD"], clone)


def main():
    cli = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    cli.add_argument("--spec", type=Path, required=True)
    cli.add_argument("--compiler-python", type=Path, default=ROOT / ".tooling/fault-cc-env/Scripts/python.exe")
    cli.add_argument("--debug-python", type=Path, default=ROOT / ".tooling/fault-debug-env/Scripts/python.exe")
    cli.add_argument("--research-python", type=Path, default=ROOT.parent / "Fault_V2_Diamond/venv/Scripts/python.exe")
    cli.add_argument("--browser-lock", type=Path, default=ROOT / ".tooling/studio-browser/package-lock.json")
    cli.add_argument("--keep", action="store_true", help="keep the clone for inspection")
    args = cli.parse_args()
    spec = args.spec.resolve(strict=True)
    python = [sys.executable, "-B"]
    before = real_state()
    work = Path(tempfile.mkdtemp(prefix="release-rehearsal-"))
    clone = work / "clone"
    started = time.monotonic()
    steps = []

    def step(name, detail):
        steps.append({"step": name, "seconds": round(time.monotonic() - started, 1), "result": detail})
        print(f"{steps[-1]['seconds']:6.1f} s  {name}: {detail}", flush=True)

    def check(at=clone):
        report = json.loads(run([*python, at / "fv.py", "lab", "release-check", *TARGET, "--spec", spec], at, ok=(0, 1)))
        return report["status"], report["blockers"]

    try:
        make_clone(clone)
        step("clone HEAD", run(["git", "rev-parse", "--short", "HEAD"], clone).strip() + " (uncommitted changes are not included)")
        status, blockers = check()
        step("before", f"{status} {blockers}")
        # Rehearse the whole path again when the owner has already answered; only the clone loses its lock.
        (clone / "contracts/board_attestation.lock.json").unlink(missing_ok=True)

        rows = read_ledger(clone)
        assumed = [row["id"] for row in rows if row["tier"] == "E" and row["status"] != "PASS"]
        for row in rows:
            if row["id"] in assumed:
                row["status"] = "PASS"
                row["limitations"] = MARK + ". " + row["limitations"]
        write_ledger(clone, rows)
        status, blockers = check()
        if (status, blockers) != ("RELEASE_BLOCKED", {"board": "PHYSICAL_ATTESTATION_REQUIRED"}):
            raise RuntimeError(f"only the attestation should be left: {status} {blockers}")
        step("assume PASS", f"{', '.join(assumed) or 'no row is open'}; only the attestation is left")

        maker = [*python, clone / "tests/make_board_attestation.py", "--spec", spec, "--root", clone]
        form = work / "form"
        run([*maker, "draft", "--out", form], clone)
        answers = json.loads((form / "answers.json").read_bytes())
        device = work / "device.txt"
        device.write_text(MARK, encoding="utf-8")
        record = [*maker, "record", "--folder", form, "--device-file", device]
        run(record, clone, ok=(1,))   # an unanswered form must be refused
        answers["answers"] = {name: True for name in answers["answers"]}
        answers["owner_statement"] = answers["channel"] = MARK
        for field in answers["device_record"]:
            answers["device_record"][field] = MARK
        (form / "answers.json").write_text(json.dumps(answers, ensure_ascii=False), encoding="utf-8", newline="\n")
        attested = run(record, clone).strip()
        step("attestation", f"empty form refused; {len(answers['runs'])} board receipts recorded")

        # The source archive is built from a commit. Evidence is packaged separately, so it is not committed here.
        run(["git", "add", "docs/acceptance/ACCEPTANCE.csv", "contracts/board_attestation.lock.json"], clone)
        run(["git", "-c", "user.name=rehearsal", "-c", "user.email=rehearsal@invalid", "-c", "commit.gpgsign=false",
             "commit", "-q", "-m", MARK], clone)
        status, blockers = check()
        if (status, blockers) != ("RELEASE_CANDIDATE", {}):
            raise RuntimeError(f"expected a candidate: {status} {blockers}")
        step("release-check", status)

        (clone / ".tooling").mkdir(exist_ok=True)
        snapshot = [*python, clone / "tests/run_local_release_snapshot.py", "--spec", spec]
        for name in ("compiler-python", "debug-python", "research-python", "browser-lock"):
            snapshot += [f"--{name}", Path(getattr(args, name.replace("-", "_"))).resolve(strict=True)]
        with ThreadPoolExecutor() as pool:
            good, wrong = [pool.submit(run, [*snapshot, "--expect", name], clone, ok=ok) for name, ok in
                           (("RELEASE_CANDIDATE", (0,)), ("RELEASE_BLOCKED", (1,)))]
            package = json.loads((clone / "evidence" / good.result().split()[-1] / "receipt.json").read_bytes())
            wrong.result()
        archive = clone / package["source_archive"]
        if sha(archive.read_bytes()) != package["archive_sha256"]:
            raise RuntimeError("archive hash differs from its receipt")
        step("package", f"{package['files_verified']} files, {package['archive_bytes']} bytes, "
                        f"{package['dependency_count']} dependencies; the wrong expectation was refused")

        unpacked = work / "unpacked"
        with ZipFile(archive) as source:
            source.extractall(unpacked)
        manifest = json.loads((unpacked / "source-manifest.json").read_bytes())
        for name, digest in manifest["files_sha256"].items():
            if sha((unpacked / name).read_bytes()) != digest:
                raise RuntimeError(f"unpacked file differs: {name}")
        run([*python, "fv.py", "contract", "inspect", *TARGET], unpacked)
        step("unpack", "every hash matches and the CLI starts from the archive")

        ledger = clone / "docs/acceptance/ACCEPTANCE.csv"
        lock = clone / "contracts/board_attestation.lock.json"
        answered = clone / "evidence" / attested / "receipt.json"
        approval = clone / "evidence" / json.loads(lock.read_bytes())["format_approval"]["run_id"] / "receipt.json"
        named = {run_id for row in rows for run_id in row["evidence_ids"].split()}
        cited, behind = (next((clone / "evidence" / run_id / "receipt.json" for run_id in answers["runs"]
                               if (run_id in named) is direct), None) for direct in (True, False))
        listed = json.loads(answered.read_bytes())

        def shrink():
            fewer = {**listed, "runs": dict(list(listed["runs"].items())[1:])}
            raw = json.dumps(fewer).encode()
            answered.write_bytes(raw)
            data = json.loads(lock.read_bytes())
            data["attestation"]["sha256"] = sha(raw)
            lock.write_text(json.dumps(data), encoding="utf-8")

        def demote():
            changed = read_ledger(clone)
            next(row for row in changed if row["tier"] == "E")["status"] = "PARTIAL"
            write_ledger(clone, changed)

        controls = {
            "a required row goes back to PARTIAL": demote,
            "a required row is removed": lambda: write_ledger(clone, read_ledger(clone)[1:]),
            "a cited raw file is deleted": cited.unlink,
            "a cited raw file is changed": lambda: cited.write_bytes(cited.read_bytes() + b" "),
            "the owner's approval of the form is changed": lambda: approval.write_bytes(approval.read_bytes() + b" "),
            "the attestation is changed": lambda: answered.write_bytes(answered.read_bytes() + b" "),
            "the attestation omits a cited run": shrink,
            "the attestation lock is removed": lock.unlink,
        }
        if behind:
            controls["a board run behind a re-audit is changed"] = lambda: behind.write_bytes(behind.read_bytes() + b" ")
        else:
            step("control", "left out: the table cites every listed board run itself, none stands only behind a re-audit")
        for name, tamper in controls.items():
            saved = {path: path.read_bytes() for path in (ledger, lock, answered, cited, behind, approval) if path}
            tamper()
            done = subprocess.run([str(part) for part in [*python, clone / "fv.py", "lab", "release-check", *TARGET,
                                                          "--spec", spec]], cwd=clone, capture_output=True, env=ENV)
            for path, raw in saved.items():
                path.write_bytes(raw)
            if done.returncode != 1 or b"RELEASE_CANDIDATE" in done.stdout:
                raise RuntimeError(f"still a candidate: {name}")
            detail = json.loads(done.stdout)["blockers"] if done.stdout.strip().startswith(b"{") else \
                done.stderr.decode("utf-8", "replace").strip().splitlines()[-1]
            step("control", f"{name} -> {detail}")
        if check() != ("RELEASE_CANDIDATE", {}):
            raise RuntimeError("the clone did not return to candidate after the controls")
        if real_state() != before:
            raise RuntimeError("the rehearsal changed the real repository")
        step("done", "REHEARSAL PASSED; the real repository is unchanged")
    finally:
        (work / "rehearsal.json").write_text(json.dumps({"note": MARK, "steps": steps}, ensure_ascii=False, indent=2),
                                             encoding="utf-8", newline="\n")
        if not args.keep:
            for name in ("clone", "unpacked"):
                shutil.rmtree(work / name, ignore_errors=True)
        print(work)


if __name__ == "__main__":
    main()
