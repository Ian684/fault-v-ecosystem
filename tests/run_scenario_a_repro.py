"""Reproduce scenario A from a clean local worktree and check two host environments."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import subprocess
import sys
from uuid import uuid4

from run_rtl import ROOT, sha


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--checkout", type=Path, required=True)
    cli.add_argument("--hardware", type=Path, required=True)
    cli.add_argument("--vivado", type=Path, required=True)
    cli.add_argument("--wsl", default="Ubuntu-D")
    args = cli.parse_args()
    checkout = args.checkout.resolve(strict=True)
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
            raise ValueError("the worktree must start clean at the local source commit")
        result["commit"] = commit
        host_args = ["-B", "-m", "unittest", "discover", "-s", "tests", "-q"]
        windows = call("windows-host", [sys.executable, *host_args], checkout)[1]
        mapped = call("wsl-path", ["wsl", "-d", args.wsl, "--", "wslpath", "-a",
                                   checkout.as_posix()])[0].decode().strip()
        linux = call("linux-host", ["wsl", "-d", args.wsl, "--cd", mapped, "--", "python3", *host_args])[1]
        counts = [int(re.search(rb"Ran (\d+) tests", raw)[1]) for raw in (windows, linux)]
        if not counts[0] or counts[0] != counts[1]:
            raise ValueError("host environments did not run the same unit subset")
        result["host_test_counts"] = {"windows": counts[0], "wsl": counts[1]}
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
