"""Stage the owner-approved Fault-V 2.0 board target manifest and verify it independently.

The manifest bytes come from a hardware Git commit, not from the working tree. Every binding is
recomputed here from Git objects and the bit/HWH files; the hardware repository's own
`make_target_manifest.py verify` runs only as a second, separate check.
Nothing in the hardware repository is written. The active lock is not changed by this script.
"""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import subprocess
import sys
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fv import ROOT, read_json, sha

MANIFEST_PATH = "v2/contracts/fv2-pynq-k4_75.target.json"
BUILD = "v2/fpga/g8_board/out/K4_75"
STAGING = ROOT / "contracts/staging/fv2-pynq-k4_75.target.json"
PHYSICAL_IDENTITY = "k8-k4-physical-c-20261207T064802Z-21ba805b"


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--hardware", type=Path, required=True)
    cli.add_argument("--manifest-commit", required=True)
    cli.add_argument("--expected-sha256", required=True, help="the approved manifest's Git content hash")
    args = cli.parse_args()
    hardware = args.hardware.resolve(strict=True)
    run_id = datetime.now(timezone.utc).strftime("k7-v2-target-staging-%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    folder = ROOT / "evidence" / run_id
    folder.mkdir()
    checks = {}
    result = {"run_id": run_id, "exit": 1, "evidence_level": "CONTRACT", "target": "fv2-pynq-k4_75",
              "scope": "staging verification of the owner-approved 2.0 board target manifest", "checks": checks}

    def git(*argv, binary=True):
        out = subprocess.run(["git", *argv], cwd=hardware, capture_output=True, timeout=60, check=True).stdout
        return out if binary else out.decode().strip()

    def blob(commit, path):
        return git("show", f"{commit}:{path}")

    def check(name, ok, detail):
        checks[name] = {"ok": bool(ok), "detail": detail}
        if not ok:
            raise ValueError(f"{name}: {detail}")

    try:
        commit = git("rev-parse", "--verify", f"{args.manifest_commit}^{{commit}}", binary=False)
        result["manifest_commit"] = commit
        raw = blob(commit, MANIFEST_PATH)
        check("manifest-hash", sha(raw) == args.expected_sha256, sha(raw))
        STAGING.parent.mkdir(parents=True, exist_ok=True)
        if STAGING.exists():
            check("staging-copy-unchanged", STAGING.read_bytes() == raw, "existing staged bytes")
        else:
            STAGING.write_bytes(raw)
        (folder / "manifest.json").write_bytes(raw)
        manifest = read_json(raw)
        check("identity", (manifest["schema"], manifest["id"], manifest["status"]) ==
              ("fv2-target-manifest/1.0.0", "fv2-pynq-k4_75", "APPROVED"), manifest["status"])
        approval = manifest["owner_approval"]
        check("owner-approval", approval["approved"] is True and approval["date"] == "2026-12-23"
              and "ADR-0029" in approval["note"] and "ADR-0038" in approval["note"], approval["note"])
        adr = [line for line in git("show", "--name-only", "--format=", commit, binary=False).splitlines()
               if "ADR-0038" in line]
        check("approval-adr-in-commit", len(adr) == 1, adr)

        hardware_commit = manifest["hardware_commit"]
        check("hardware-commit-form", re.fullmatch("[0-9a-f]{40}", hardware_commit), hardware_commit)
        ancestor = subprocess.run(["git", "merge-base", "--is-ancestor", hardware_commit, commit], cwd=hardware,
                                  timeout=60).returncode
        check("hardware-commit-ancestor", ancestor == 0, f"{hardware_commit} before {commit}")
        result["hardware_commit"] = hardware_commit

        bound = {path: digest for group in manifest["bound_files"].values() for path, digest in group.items()}
        wrong = {path: sha(blob(hardware_commit, path)) for path, digest in bound.items()
                 if sha(blob(hardware_commit, path)) != digest}
        check("bound-files", not wrong, f"{len(bound)} files, mismatches {wrong}")

        sources = manifest["bitstream_sources"]
        wrong = {path: entry for path, entry in sources.items()
                 if sha(blob(hardware_commit, path)) != entry["git_blob_sha256"]}
        check("bitstream-source-blobs", not wrong, f"{len(sources)} files, mismatches {list(wrong)}")

        build = hardware / BUILD
        board = manifest["board"]
        for key in ("bitstream", "hwh"):
            path = build / Path(board[key]["file"].split()[0]).name
            data = path.read_bytes()
            check(f"{key}-bytes", (sha(data), len(data)) == (board[key]["sha256"], board[key]["bytes"]),
                  f"{path.name} {sha(data)} {len(data)}")
        check("build-json", sha((build / "build.json").read_bytes()) == board["build_json_sha256"], "build.json")
        listing = (build / "sources.sha256").read_bytes()
        check("sources-list", sha(listing) == board["sources_sha256_file"], "sources.sha256")
        built = {line.split()[1]: line.split()[0] for line in listing.decode().splitlines() if line.strip()}
        wrong = [path for path, entry in sources.items()
                 if built.get(path.removeprefix("v2/")) != entry["built_bytes_sha256"]]
        check("built-source-bytes", not wrong and len(built) == len(sources), f"{len(built)} listed, mismatches {wrong}")

        restore = manifest["recovery"]["restore_1_0"]
        v1 = read_json((ROOT / "contracts/target.lock.json").read_bytes())
        demo = next(entry for entry in v1["targets"] if entry["id"] == "fv1-fpga-demo")["source_sha256"]
        for key in ("bit", "hwh"):
            item = restore[key]
            actual = sha(blob(restore["commit"], item["path"]))
            check(f"restore-{key}", actual == item["sha256"] and demo.get(item["path"]) == item["sha256"],
                  f"{item['path']} {actual}; v1 lock {demo.get(item['path'])}")

        regs = board["expected_registers"]
        physical = read_json((ROOT / "evidence" / PHYSICAL_IDENTITY / "receipt.json").read_bytes())["board"]
        check("registers-match-archived-board-identity",
              int(regs["ID"], 16) == physical["id"] and regs["CAND_ID"] == physical["candidate"]
              and abs(board["fclk0_mhz"] - physical["clock_mhz"]) < 0.001,
              f"manifest {regs} {board['fclk0_mhz']}; archived {physical}")
        bundles = sorted((ROOT / "tests/k4_bundle_manifests").glob("*.json"))
        same = [read_json(path.read_bytes())["files_sha256"] for path in bundles]
        check("k4-bundles-use-this-image",
              all((entry["fv2.bit"], entry["fv2.hwh"]) == (board["bitstream"]["sha256"], board["hwh"]["sha256"])
                  for entry in same), f"{len(same)} bundles")
        upstream = sorted({read_json(path.read_bytes())["upstream_commit"] for path in bundles})
        result["k4_bundle_upstream_commits"] = upstream

        generator = hardware / "v2/scripts/make_target_manifest.py"
        check("generator-matches-bound", sha(generator.read_bytes()) == bound["v2/scripts/make_target_manifest.py"],
              "working-tree make_target_manifest.py")
        proc = subprocess.run([sys.executable, "-B", str(generator), "verify", str(STAGING)], cwd=hardware,
                              capture_output=True, timeout=300)
        (folder / "hardware-verify.stdout").write_bytes(proc.stdout)
        (folder / "hardware-verify.stderr").write_bytes(proc.stderr)
        check("hardware-verify", proc.returncode == 0, f"exit {proc.returncode}")
        result["exit"] = 0
    except (OSError, ValueError, KeyError, TypeError, StopIteration, subprocess.SubprocessError) as exc:
        result["error"] = str(exc)
    result["files_sha256"] = {path.name: sha(path.read_bytes()) for path in sorted(folder.iterdir())}
    (folder / "receipt.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps({key: result[key] for key in ("run_id", "exit", "error") if key in result}))
    return result["exit"]


if __name__ == "__main__":
    raise SystemExit(main())
