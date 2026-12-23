"""Stage the owner-approved second 2.0 board target fv2-pynq-h2t-k4_62 and verify it independently.

Same method as tests/run_v2_target_staging.py (ADR 0022): the manifest bytes come from a hardware Git
commit, every binding is recomputed here from Git objects and the bit/HWH files, and the hardware
repository's own `make_target_manifest_h2t.py verify` runs only as a second, separate check. The
default target fv2-pynq-k4_75 must stay byte-for-byte unchanged; this script checks that too.
Nothing in the hardware repository is written. The lock is not changed by this script.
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
from fv import ROOT, read_json, sha  # noqa: E402

TARGET = "fv2-pynq-h2t-k4_62"
MANIFEST_PATH = "v2/contracts/fv2-pynq-h2t-k4_62.target.json"
BUILD = "v2/fpga/h2t_board/out/H2T5_K4_62_main"
STAGING = ROOT / "contracts/staging/fv2-pynq-h2t-k4_62.target.json"
DEFAULT = ROOT / "contracts/fv2-pynq-k4_75.target.json"
DEFAULT_SHA256 = "1c6eeb44ced7f8d369ed1cc37cf9e2b7a0d5647f98afe2b85aab127effb29a25"
ADR = "v2/docs/research/ADR/ADR-0035-h2t-board-target.md"
SHARED_MAP = ("imem", "dmem", "scratchpad", "program_status", "sequencer_mmio", "stream_io")


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--hardware", type=Path, required=True)
    cli.add_argument("--manifest-commit", required=True)
    cli.add_argument("--expected-sha256", required=True, help="the approved manifest's Git content hash")
    args = cli.parse_args()
    hardware = args.hardware.resolve(strict=True)
    run_id = datetime.now(timezone.utc).strftime("k7-v2-h2t-target-staging-%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    folder = ROOT / "evidence" / run_id
    folder.mkdir()
    checks = {}
    result = {"run_id": run_id, "exit": 1, "evidence_level": "CONTRACT", "target": TARGET,
              "scope": "staging verification of the owner-approved second (opt-in) 2.0 board target manifest",
              "checks": checks}

    def git(*argv, binary=True):
        out = subprocess.run(["git", *argv], cwd=hardware, capture_output=True, timeout=60, check=True).stdout
        return out if binary else out.decode().strip()

    def blob(commit, path):
        return git("show", f"{commit}:{path}")

    def ancestor(older, newer):
        return subprocess.run(["git", "merge-base", "--is-ancestor", older, newer], cwd=hardware,
                              timeout=60).returncode == 0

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
              ("fv2-target-manifest/1.0.0", TARGET, "APPROVED"), manifest["status"])
        approval = manifest["owner_approval"]
        check("owner-approval", approval["approved"] is True and approval["date"] == "2026-12-23"
              and "ADR-0035" in approval["note"] and "opt-in" in approval["note"], approval["note"])
        adr = blob(commit, ADR)
        check("approval-adr-bound", sha(adr) == manifest["bound_files"]["decision"][ADR], ADR)
        check("board-measured", manifest["evidence_class"].startswith("BOARD_MEASURED")
              and manifest["board"]["board_run"]["status"].startswith("PASS"), manifest["evidence_class"][:40])

        hardware_commit = manifest["hardware_commit"]
        build_commit = manifest["bitstream_build_commit"]
        check("hardware-commit-form", re.fullmatch("[0-9a-f]{40}", hardware_commit)
              and re.fullmatch("[0-9a-f]{40}", build_commit), f"{hardware_commit} {build_commit}")
        check("commit-order", ancestor(build_commit, hardware_commit) and ancestor(hardware_commit, commit),
              f"{build_commit} <= {hardware_commit} <= {commit}")
        result.update(hardware_commit=hardware_commit, bitstream_build_commit=build_commit)

        bound = {path: digest for group in manifest["bound_files"].values() for path, digest in group.items()}
        wrong = {path: sha(blob(hardware_commit, path)) for path, digest in bound.items()
                 if sha(blob(hardware_commit, path)) != digest}
        check("bound-files", not wrong, f"{len(bound)} files, mismatches {wrong}")

        sources = manifest["bitstream_sources"]
        wrong = [path for path, entry in sources.items()
                 if sha(blob(hardware_commit, path)) != entry["git_blob_sha256"]
                 or sha(blob(build_commit, path)) != entry["git_blob_sha256"]]
        check("bitstream-source-blobs", not wrong,
              f"{len(sources)} files equal at hardware and build commit, mismatches {wrong}")

        build = hardware / BUILD
        board = manifest["board"]
        for key in ("bitstream", "hwh"):
            path = build / Path(board[key]["file"].split()[0]).name
            data = path.read_bytes()
            check(f"{key}-bytes", (sha(data), len(data)) == (board[key]["sha256"], board[key]["bytes"]),
                  f"{path.name} {sha(data)} {len(data)}")
        check("build-dict", sha((build / "build.tcl.dict").read_bytes()) == board["build_dict_sha256"],
              "build.tcl.dict")
        listing = (build / "sources.sha256").read_bytes()
        check("sources-list", sha(listing) == board["sources_sha256_file"], "sources.sha256")
        built = {}
        for line in listing.decode().splitlines():
            if line.strip() and not line.startswith("#"):
                worktree, gitblob, path = line.split()
                built[path] = (worktree, gitblob)
        wrong = [path for path, entry in sources.items()
                 if built.get(path) != (entry["built_bytes_sha256"], entry["git_blob_sha256"])]
        check("built-source-bytes", not wrong and len(built) == len(sources), f"{len(built)} listed, mismatches {wrong}")

        receipts = board["board_run"]["receipts_sha256"]
        evidence = manifest["bound_files"]["board_evidence"]
        external = {path: blob(hardware_commit, path).decode() for path in evidence if path.endswith(".EXTERNAL.txt")}
        missing = [name for name, digest in receipts.items() if digest not in evidence.values()
                   and not any(f"sha256: {digest}" in text for text in external.values())]
        check("board-receipts-bound", not missing,
              f"{sorted(receipts)} bound in board_evidence or a bound EXTERNAL.txt; missing {missing}")
        # Receipts kept outside Git: hash the file the bound EXTERNAL.txt names, when it is on this machine.
        outside = {}
        for text in external.values():
            path = Path(re.search(r"path:\s+(.+)", text).group(1).strip())
            digest = re.search(r"sha256:\s+([0-9a-f]{64})", text).group(1)
            outside[str(path)] = {"expected": digest, "present": path.is_file()}
            if path.is_file():
                outside[str(path)]["sha256"] = sha(path.read_bytes())
        check("external-receipts", all(item.get("sha256", item["expected"]) == item["expected"]
                                       for item in outside.values()), outside)
        result["board_run"] = {"status": board["board_run"]["status"], "fclk0_mhz": board["fclk0_mhz"]}

        default_raw = DEFAULT.read_bytes()
        check("default-target-unchanged", sha(default_raw) == DEFAULT_SHA256, sha(default_raw))
        default = read_json(default_raw)
        same_map = {key: (default["abi"]["memory_map"][key], manifest["abi"]["memory_map"].get(key))
                    for key in SHARED_MAP}
        check("shared-memory-map", all(a == b for a, b in same_map.values()), same_map)
        check("halt-causes", manifest["isa"]["halt_causes"] == default["isa"]["halt_causes"],
              manifest["isa"]["halt_causes"])
        regs, base = board["expected_registers"], default["board"]["expected_registers"]
        check("identity-registers", regs == base, f"{regs} vs default {base}")
        check("seq-cert-off", int(regs["PARAMS"], 16) == 0x90083128, regs["PARAMS"])
        result["differences_from_default"] = {
            "march": [default["isa"]["march"], manifest["isa"]["march"]],
            "new_memory_map": {key: value for key, value in manifest["abi"]["memory_map"].items() if key not in SHARED_MAP},
            "fclk0_mhz": [default["board"]["fclk0_mhz"], board["fclk0_mhz"]],
            "halt_mode": manifest["isa"]["halt_mode_vs_k4_75"]}

        generator = hardware / "v2/scripts/make_target_manifest_h2t.py"
        check("generator-matches-bound",
              sha(generator.read_bytes()) == bound["v2/scripts/make_target_manifest_h2t.py"],
              "working-tree make_target_manifest_h2t.py")
        proc = subprocess.run([sys.executable, "-B", str(generator), "verify", str(STAGING)], cwd=hardware,
                              capture_output=True, timeout=600)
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
