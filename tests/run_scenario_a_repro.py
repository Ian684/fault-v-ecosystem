"""Reproduce scenario A from a clean local checkout and run the whole unit suite on two hosts.

Every test must run on at least one host. A skip on Linux is no longer an error by itself: some tests read files under
Windows paths. Two modules need an interpreter of their own and get a run of their own: the G10b rehearsal
(python -I, NumPy) and the waveform reader (PyVCD).
"""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import subprocess
import sys
from uuid import uuid4

from run_rtl import ROOT, sha


def never_run(logs, own=()):
    """Tests that every host skipped, except those of the modules with a run of their own."""
    skipped = set.intersection(*({name.decode() for name in re.findall(rb"^SKIPPED ([\w.]+): ", log, re.M)} for log in logs))
    return sorted(name for name in skipped if name.split(".")[0] not in own)


def main():
    cli = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    cli.add_argument("--checkout", type=Path, required=True)
    cli.add_argument("--hardware", type=Path, required=True)
    cli.add_argument("--vivado", type=Path, required=True)
    cli.add_argument("--compiler-python", type=Path, default=ROOT / ".tooling/fault-cc-env/Scripts/python.exe",
                     help="runs the suite on Windows: Python with NumPy and ONNX")
    cli.add_argument("--wsl", default="Ubuntu-D")
    args = cli.parse_args()
    checkout, python = args.checkout.resolve(strict=True), str(args.compiler_python.resolve())
    if checkout == ROOT:
        cli.error("--checkout must be a separate local Git checkout")
    run_id = datetime.now(timezone.utc).strftime("k9-scenario-a-repro-%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    folder = ROOT / "evidence" / run_id
    folder.mkdir()
    result = {"run_id": run_id, "exit": 1, "scope": "v1 scenario A clean checkout, Windows and WSL host tests",
              "commands": {}}

    def call(name, command, work=ROOT):
        proc = subprocess.run(command, cwd=work, capture_output=True, timeout=900)  # the suite grew past 150 s (2026-12-19)
        (folder / f"{name}.stdout").write_bytes(proc.stdout)
        (folder / f"{name}.stderr").write_bytes(proc.stderr)
        result["commands"][name] = {"argv": command, "cwd": str(work), "exit": proc.returncode}
        if proc.returncode:
            raise ValueError(f"{name} exited {proc.returncode}")
        return proc.stdout, proc.stderr

    try:
        commit = call("main-head", ["git", "rev-parse", "HEAD"])[0].decode().strip()
        if (call("checkout-head", ["git", "rev-parse", "HEAD"], checkout)[0].decode().strip() != commit
                or call("checkout-clean", ["git", "status", "--porcelain=v1"], checkout)[0]):
            raise ValueError("the checkout must start clean at the local source commit")
        result["commit"] = commit
        suite = ["-B", "tests/run_unit_tests.py", "--list-skipped"]
        windows = call("windows-host", [python, *suite], checkout)[0]
        mapped = call("wsl-path", ["wsl", "-d", args.wsl, "--", "wslpath", "-a",
                                   checkout.as_posix()])[0].decode().strip()
        linux = call("linux-host", ["wsl", "-d", args.wsl, "--cd", mapped, "--", "python3", *suite])[0]
        counts = [int(re.search(rb"^Ran (\d+) tests", raw, re.M)[1]) for raw in (windows, linux)]
        if not counts[0] or counts[0] != counts[1]:
            raise ValueError("the hosts do not have the same tests")
        own = {"test_g10b_board_audit": [python, "-I", "-B", "tests/test_g10b_board_audit.py"],
               "test_debug_offline": [sys.executable, "-B", "-m", "unittest", "discover", "-s", "tests", "-p", "test_debug_offline.py"]}
        for module, command in own.items():
            if not re.search(rb"^OK\s*$", call(f"windows-{module}", command, checkout)[1], re.M):
                raise ValueError(f"{module} skipped tests in its own run")
        if missing := never_run((windows, linux), own):
            raise ValueError(f"no host ran {', '.join(missing)}")
        result["host_test_counts"] = {"windows": counts[0], "wsl": counts[1]}
        result["skipped_on_both_hosts_run_separately"] = never_run((windows, linux))
        details = []
        for name, work in (("main-run", ROOT), ("clean-run", checkout)):
            command = [sys.executable, "-B", "tests/run_scenario_a.py", "--hardware", str(args.hardware.resolve()),
                       "--vivado", str(args.vivado.resolve())]
            summary = json.loads(call(name, command, work)[0])
            source = work / "evidence" / summary["run_id"]
            record = json.loads((source / "receipt.json").read_bytes())
            if record["exit"] or record["compared_boots"] != 2:
                raise ValueError("scenario A did not complete both RTL boots")
            if work == checkout:
                archive = ROOT / "evidence" / summary["run_id"]
                archive.mkdir()
                for relative, digest in record["files_sha256"].items():
                    artifact = (source / relative).resolve(strict=True)
                    if not artifact.is_relative_to(source) or sha(raw := artifact.read_bytes()) != digest:
                        raise ValueError(f"clean checkout artifact mismatch: {relative}")
                    target = archive / relative
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(raw)
                (archive / "receipt.json").write_bytes((source / "receipt.json").read_bytes())
            details.append(record)
        fields = ("source_sha256", "firmware_sha256", "package_sha256", "uart_sha256", "expected_io", "custom_dot4_results")
        if any(details[0][field] != details[1][field] for field in fields):
            raise ValueError("clean checkout did not reproduce the same package or observations")
        result.update(exit=0, runs=[row["run_id"] for row in details],
                      matching={field: details[0][field] for field in fields})
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as exc:
        result["error"] = str(exc)
    result["files_sha256"] = {path.name: sha(path.read_bytes()) for path in folder.iterdir()}
    (folder / "receipt.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps({key: result[key] for key in ("run_id", "exit", "runs", "error") if key in result}))
    return result["exit"]


if __name__ == "__main__":
    raise SystemExit(main())
