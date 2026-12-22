"""Capture an auditable local source archive, dependency inventory and release result."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import sys
from uuid import uuid4
from zipfile import ZipFile

from run_rtl import ROOT, execute, sha


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    for name in ("spec", "compiler-python", "debug-python", "research-python", "browser-lock"):
        cli.add_argument(f"--{name}", type=Path, required=True)
    cli.add_argument("--expect", choices=("RELEASE_BLOCKED", "RELEASE_CANDIDATE"), default="RELEASE_BLOCKED",
                     help="the release-check result this snapshot must record; the final package needs RELEASE_CANDIDATE")
    args = cli.parse_args()
    run = datetime.now(timezone.utc).strftime("k9-local-packaging-%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    evidence = ROOT / "evidence" / run
    work = ROOT / ".tooling" / run
    evidence.mkdir()
    work.mkdir()
    commit = execute(["git", "-C", str(ROOT), "rev-parse", "HEAD"], evidence, "source-commit").strip()
    python = [sys.executable, "-B"]
    archive = work / "source.zip"
    built = json.loads(execute([*python, str(ROOT / "packages/fault-lab/archive_source.py"),
                                "--commit", commit, "--output", str(archive)], evidence, "source-archive"))
    if sha(archive.read_bytes()) != built["archive_sha256"]:
        raise ValueError("saved source archive digest differs")
    with ZipFile(archive) as package:
        (evidence / "source-manifest.json").write_bytes(package.read("source-manifest.json"))
    sbom = evidence / "sbom.cdx.json"
    inventory = [*python, str(ROOT / "packages/fault-lab/local_sbom.py")]
    for name in ("compiler-python", "debug-python", "research-python", "browser-lock"):
        inventory.extend((f"--{name}", str(getattr(args, name.replace("-", "_")).resolve())))
    execute([*inventory, "--output", str(sbom)], evidence, "inventory")
    command = [*python, str(ROOT / "fv.py"), "lab", "release-check", "--target", "fv1-asic-core",
               "--spec", str(args.spec.resolve())]
    preflight = subprocess.run(command, cwd=ROOT, capture_output=True, timeout=120)
    (evidence / "release.stdout").write_bytes(preflight.stdout)
    (evidence / "release.stderr").write_bytes(preflight.stderr)
    (evidence / "release.json").write_text(json.dumps({"command": command, "exit": preflight.returncode}),
                                           encoding="utf-8", newline="\n")
    report = json.loads(preflight.stdout)
    if (report["status"] != args.expect or preflight.returncode != int(args.expect == "RELEASE_BLOCKED")
            or bool(report["blockers"]) != (args.expect == "RELEASE_BLOCKED")):
        raise ValueError(f"release-check returned {report['status']}, expected {args.expect}")
    receipt = {"run_id": run, "exit": 0, **built, "source_archive": archive.relative_to(ROOT).as_posix(),
               "release_status": report["status"], "required_counts": report["status_counts"]["E"],
               "dependency_count": len(json.loads(sbom.read_bytes())["components"]),
               "files_sha256": {p.name: sha(p.read_bytes()) for p in sorted(evidence.iterdir())}}
    (evidence / "receipt.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(run)


if __name__ == "__main__":
    main()
