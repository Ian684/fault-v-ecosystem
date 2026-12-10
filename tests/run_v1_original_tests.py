"""Run every test file committed in the original Fault-V repository at the v1 pin.

The pinned commit is exported with git archive into a clean folder and each test file runs
with unittest under the Linux host (WSL), as the original demos were developed for Linux.
Results are recorded as they are; nothing is skipped silently. A test whose inputs are not
part of the commit is reported as HISTORICAL_ONLY with the concrete reason.
"""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import subprocess
import tarfile
from uuid import uuid4

from run_rtl import ROOT, load_profile, sha

EXPORT = ("demo", "final/design", "history/22_asic_routing_antenna/asic_routing")
ANTENNA = "history/22_asic_routing_antenna/asic_routing/scripts/test_antenna_metadata_gate.py"
ANTENNA_IMAGE = "ghcr.io/librelane/librelane@sha256:02d50f259d483979e126ef188a50f5b61e1d285b9d538312f280b087439b0302"


def wsl(distro, script, timeout=900):
    return subprocess.run(["wsl", "-d", distro, "--", "bash", "-lc", script], capture_output=True, timeout=timeout)


ANTENNA_ODB = "runs/routed_desktop_residual_four_20261026_174504/final/odb/fault_v_asic_top.odb"
ANTENNA_ODB_SHA256 = "196e8c9b7d74a0000d8b0869b9b6d2cc9ad7a73b7b44b6a3f389ce25d758cc16"


def run_antenna(args, work, base, path, logs):
    """Run the committed antenna test in the layout it was written for.

    The test mounts its parent folder as /work and the checker reads /work/routing, so the exported
    asic_routing folder is staged as <stage>/routing. The test file and checker are not modified;
    only the gitignored ODB is supplied, after its hash is checked against the hash the test asserts.
    """
    raw = args.antenna_odb.read_bytes()
    if sha(raw) != ANTENNA_ODB_SHA256:
        return {"status": "FAIL", "reason": "supplied ODB hash differs from the hash the test asserts"}
    committed = work / "src" / "history/22_asic_routing_antenna/asic_routing"
    stage = work / "antenna-stage"
    routing = stage / "routing"
    import shutil
    shutil.copytree(committed, routing)
    target = routing / ANTENNA_ODB
    target.parent.mkdir(parents=True)
    target.write_bytes(raw)
    image = wsl(args.wsl, f"docker image inspect --format '{{{{.Id}}}}' {ANTENNA_IMAGE}")
    folder = f"{base}/../antenna-stage/routing/scripts"
    run = wsl(args.wsl, f"cd {json.dumps(folder)} && PYTHONDONTWRITEBYTECODE=1 timeout 1200 python3 -B "
                        f"{Path(path).name}", timeout=1500)
    output = run.stdout + run.stderr
    (logs / (path.replace("/", "__") + ".log")).write_bytes(output)
    receipt_path = routing / "reports/antenna_model/negative_coverage.json"
    coverage = json.loads(receipt_path.read_bytes()) if receipt_path.exists() else None
    if coverage is not None:
        (logs / "antenna_negative_coverage.json").write_bytes(receipt_path.read_bytes())
    log_path = routing / "reports/antenna_model/negative_coverage.log"
    if log_path.exists():
        (logs / "antenna_negative_coverage.log").write_bytes(log_path.read_bytes())
    passed = run.returncode == 0 and coverage is not None and coverage.get("pass") is True
    return {"status": "PASS" if passed else "FAIL", "exit": run.returncode, "tests": 1,
            "outcome": "script assertions passed" if passed else "script failed",
            "image_id": image.stdout.decode().strip(), "odb_sha256": ANTENNA_ODB_SHA256,
            "layout": "exported asic_routing staged as routing; test and checker unmodified",
            "log_sha256": sha(output)}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--hardware", type=Path, required=True)
    parser.add_argument("--wsl", default="Ubuntu-D")
    parser.add_argument("--antenna-odb", type=Path,
                        help="local copy of the gitignored routed ODB the antenna test reads; runs that test unmodified")
    args = parser.parse_args()
    profile, _ = load_profile("fv1-fpga-demo")
    commit = profile["hardware_commit"]
    run_id = datetime.now(timezone.utc).strftime("v1-original-tests-%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    folder = ROOT / "evidence" / run_id
    logs = folder / "logs"
    logs.mkdir(parents=True)
    work = ROOT / ".tooling" / run_id
    work.mkdir(parents=True)
    hardware = args.hardware.resolve()
    full = subprocess.run(["git", "-C", str(hardware), "rev-parse", commit + "^{commit}"],
                          capture_output=True, text=True, check=True).stdout.strip()
    tree = subprocess.run(["git", "-C", str(hardware), "rev-parse", commit + "^{tree}"],
                          capture_output=True, text=True, check=True).stdout.strip()
    archive = work / "source.tar"
    with archive.open("wb") as stream:
        subprocess.run(["git", "-C", str(hardware), "-c", "core.autocrlf=false", "archive", "--format=tar", full, *EXPORT], stdout=stream, check=True)
    with tarfile.open(archive) as bundle:
        bundle.extractall(work / "src", filter="data")
    listed = subprocess.run(["git", "-C", str(hardware), "ls-tree", "-r", "--name-only", full],
                            capture_output=True, text=True, check=True).stdout.splitlines()
    tests = sorted(path for path in listed if re.search(r"(^|/)test_[^/]*\.py$", path))
    linux = wsl(args.wsl, "wslpath -a " + json.dumps(str(work / "src").replace("\\", "/")))
    base = linux.stdout.decode().strip()
    host = wsl(args.wsl, "uname -sr; python3 --version; python3 -c 'import numpy, paramiko; "
                         "print(\"numpy\", numpy.__version__); print(\"paramiko\", paramiko.__version__)'")
    results = []
    for path in tests:
        blob = subprocess.run(["git", "-C", str(hardware), "show", f"{full}:{path}"], capture_output=True, check=True).stdout
        exported = (work / "src" / path).read_bytes()
        entry = {"test": path, "sha256": sha(blob), "export_matches_commit": sha(exported) == sha(blob)}
        if path == ANTENNA and args.antenna_odb:
            entry.update(run_antenna(args, work, base, path, logs))
            results.append(entry)
            continue
        if path == ANTENNA:
            entry.update(status="HISTORICAL_ONLY", reason=(
                "Reads runs/routed_desktop_residual_four_20261026_174504/final/odb/fault_v_asic_top.odb, which the "
                "commit ignores (.gitignore runs/), mounts its parent as /work and changes to /work/routing although "
                "the committed folder is asic_routing, and needs the LibreLane image " + ANTENNA_IMAGE +
                ", which is not present on this host. It belongs to the Week24 ASIC routing workspace, not the v1 "
                "baseline, and is not executed here."))
            results.append(entry)
            continue
        name = path.replace("/", "__")
        folder_path = f"{base}/{Path(path).parent.as_posix()}"
        run = wsl(args.wsl, f"cd {json.dumps(folder_path)} && PYTHONDONTWRITEBYTECODE=1 timeout 600 "
                            f"python3 -B -m unittest -v {Path(path).stem}")
        output = run.stdout + run.stderr
        (logs / f"{name}.log").write_bytes(output)
        text = output.decode(errors="replace")
        ran = re.search(r"Ran (\d+) tests?", text)
        summary = re.search(r"\n(OK|FAILED)( \(([^)]*)\))?\s*$", text)
        entry.update(exit=run.returncode, tests=int(ran[1]) if ran else 0,
                     outcome=summary[0].strip() if summary else "NO_SUMMARY", log_sha256=sha(output))
        entry["status"] = "PASS" if run.returncode == 0 and summary and summary[1] == "OK" else "FAIL"
        results.append(entry)
    executed = [item for item in results if item["status"] in ("PASS", "FAIL")]
    receipt = {
        "run_id": run_id, "hardware_commit": full, "hardware_tree": tree,
        "exported_paths": list(EXPORT), "host": host.stdout.decode(errors="replace").strip().splitlines(),
        "evidence_level": "HOST_TESTS",
        "scope": ("Original committed host-level tests: packet protocol, validators, board-result checks and "
                  "deployment helpers with fakes. They do not rerun the board; B0-B2 cycle counts come from the "
                  "fresh RTL run v1-cnn-20261203T101811Z-58b6d760 and archived board numbers stay HISTORICAL."),
        "test_files": len(tests), "executed_files": len(executed),
        "passed_files": sum(item["status"] == "PASS" for item in results),
        "tests_run": sum(item.get("tests", 0) for item in executed),
        "results": results,
    }
    receipt["exit"] = 0 if all(item["status"] == "PASS" for item in executed) and all(
        item["export_matches_commit"] for item in results) else 1
    receipt["files_sha256"] = {f"logs/{item.name}": sha(item.read_bytes()) for item in sorted(logs.iterdir())}
    (folder / "receipt.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps({key: receipt[key] for key in ("run_id", "exit", "test_files", "executed_files", "passed_files", "tests_run")}))


if __name__ == "__main__":
    main()
