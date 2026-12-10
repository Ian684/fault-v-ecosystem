"""Staging diff between the pinned 1.0 profiles and the locked 2.0 target manifest (CT08).

Compares ISA, custom instructions, halt causes, memory map, boot and numeric identity field by field,
and checks that the 1.0 targets are unchanged: the 1.0 lock entries and profile bytes equal the last
commit's, and every 1.0 source hash still verifies against the pinned hardware commit.
"""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import sys
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fv import CONTRACTS, ROOT, TARGETS, load_profile, read_json, sha, verify_sources, verify_v2_targets

ZMMUL = ["MUL", "MULH", "MULHSU", "MULHU"]


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--hardware", type=Path, required=True)
    cli.add_argument("--baseline", default="HEAD", help="ecosystem commit whose 1.0 lock must be unchanged")
    args = cli.parse_args()
    run_id = datetime.now(timezone.utc).strftime("k7-v2-compatibility-%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    folder = ROOT / "evidence" / run_id
    folder.mkdir()
    result = {"run_id": run_id, "exit": 1, "evidence_level": "CONTRACT", "scope": "1.0 to 2.0 staging diff"}
    try:
        v2_status = verify_v2_targets(args.hardware)
        lock = read_json((CONTRACTS / "target.lock.json").read_bytes())
        entry = lock["v2_targets"][0]
        v2 = read_json((CONTRACTS / entry["manifest"]).read_bytes())
        v1, _ = load_profile("fv1-asic-core")

        def show(path):
            return subprocess.run(["git", "show", f"{args.baseline}:{path}"], cwd=ROOT, capture_output=True,
                                  check=True, timeout=60).stdout

        old_lock = read_json(show("contracts/target.lock.json"))
        unchanged = {
            "lock_targets_equal_baseline": old_lock["targets"] == lock["targets"]
                                           and old_lock["hardware_commit"] == lock["hardware_commit"],
            "profiles_equal_baseline": {name: show(f"contracts/{name}.json") == (CONTRACTS / f"{name}.json").read_bytes()
                                        for name in sorted(TARGETS)},
            "verified_v1_sources": {name: verify_sources(*load_profile(name), args.hardware) for name in sorted(TARGETS)},
        }
        if not (unchanged["lock_targets_equal_baseline"] and all(unchanged["profiles_equal_baseline"].values())):
            raise ValueError("the 1.0 targets changed")

        v1_custom = {item["name"] for item in v1["isa"]["custom"]}
        v2_custom = {name for group in v2["isa"]["custom"].values() for name in group.values()}
        v1_regions = {item["name"].lower(): (item["base"], item["size"]) for item in v1["memory_map"]}
        v2_regions = {name.lower(): (int(base, 16), size) for name, (base, size) in v2["abi"]["memory_map"].items()}
        alias = {"imem": "imem", "dmem": "dmem", "scratch": "scratchpad", "status": "program_status"}
        shared = {name: {"v1": v1_regions[name], "v2": v2_regions[other], "equal": v1_regions[name] == v2_regions[other]}
                  for name, other in alias.items()}
        diff = {
            "isa": {"v1_standard_count": len(v1["isa"]["standard"]), "v2_march": v2["isa"]["march"],
                    "added": ZMMUL if v2["isa"]["zmmul"] == ZMMUL else v2["isa"]["zmmul"],
                    "removed": [], "note": v2["isa"]["base"]},
            "custom_instructions": {"same_names": v1_custom == v2_custom, "only_v1": sorted(v1_custom - v2_custom),
                                    "only_v2": sorted(v2_custom - v1_custom),
                                    "v2_semantics": v2["isa"]["custom_semantics"]},
            "halt_causes_equal": v1["isa"]["halt_causes"] == v2["isa"]["halt_causes"],
            "memory": {"shared": shared,
                       "only_v1": {name: v1_regions[name] for name in v1_regions if name not in alias},
                       "only_v2": {name: v2_regions[name] for name in v2_regions if name not in alias.values()}},
            "boot": {"v1": v1["boot_protocol"], "v2": v2["boot"]["method"]},
            "numeric": {"v1": v1["numeric"], "v2": v2["numeric"]["id"]},
            "stream": {"v1": v1["stream"], "v2": v2["stream"]},
            "build_target_status": entry["status"],
        }
        result.update(exit=0, v2_target=v2_status, v1_unchanged=unchanged, diff=diff)
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as exc:
        result["error"] = str(exc)
    (folder / "diff.json").write_text(json.dumps(result.get("diff"), indent=2) + "\n", encoding="utf-8", newline="\n")
    result["files_sha256"] = {path.name: sha(path.read_bytes()) for path in sorted(folder.iterdir())}
    (folder / "receipt.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps({key: result[key] for key in ("run_id", "exit", "error") if key in result}))
    return result["exit"]


if __name__ == "__main__":
    raise SystemExit(main())
