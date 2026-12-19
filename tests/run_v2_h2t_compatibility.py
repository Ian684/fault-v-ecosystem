"""Staging diff between the default 2.0 target fv2-pynq-k4_75 and the second target fv2-pynq-h2t-k4_62 (ADR 0041).

Compares ISA, halt causes, memory map, boot, numeric identity, identity registers, clock and the bitstream
source lists field by field, and checks that the default target is unchanged: its lock entry equals the
baseline commit's and its manifest bytes still hash to the locked value.
"""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import sys
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fv import CONTRACTS, ROOT, read_json, sha, verify_v2_targets  # noqa: E402

DEFAULT, SECOND = "fv2-pynq-k4_75", "fv2-pynq-h2t-k4_62"


def diff(a, b):
    """Keys whose values differ, with both values; keys present on one side only."""
    keys = sorted(set(a) | set(b))
    return {key: {"k4_75": a.get(key), "h2t_k4_62": b.get(key)} for key in keys if a.get(key) != b.get(key)}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--hardware", type=Path, required=True)
    cli.add_argument("--baseline", default="HEAD", help="ecosystem commit whose default lock entry must be unchanged")
    args = cli.parse_args()
    run_id = datetime.now(timezone.utc).strftime("k7-v2-h2t-compatibility-%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    folder = ROOT / "evidence" / run_id
    folder.mkdir()
    result = {"run_id": run_id, "exit": 1, "evidence_level": "CONTRACT", "target": SECOND,
              "scope": "fv2-pynq-k4_75 to fv2-pynq-h2t-k4_62 staging diff"}
    try:
        status = verify_v2_targets(args.hardware)
        lock = read_json((CONTRACTS / "target.lock.json").read_bytes())
        entries = {item["id"]: item for item in lock["v2_targets"]}
        base = read_json(subprocess.run(["git", "show", f"{args.baseline}:contracts/target.lock.json"], cwd=ROOT,
                                        capture_output=True, check=True, timeout=60).stdout)
        old = next(item for item in base["v2_targets"] if item["id"] == DEFAULT)
        if entries[DEFAULT] != old or status[DEFAULT]["status"] != "ACTIVE":
            raise ValueError("the default 2.0 target's lock entry changed")
        if status[SECOND]["status"] not in {"APPROVED_STAGED", "ACTIVE"} or not status[SECOND]["matches_hardware_git"]:
            raise ValueError(f"the second target is not a staged, hardware-equal manifest: {status[SECOND]}")
        a = read_json((CONTRACTS / entries[DEFAULT]["manifest"]).read_bytes())
        b = read_json((CONTRACTS / entries[SECOND]["manifest"]).read_bytes())
        sa, sb = a["bitstream_sources"], b["bitstream_sources"]
        sources = {
            "same_path_same_blob": sorted(p for p in sa if p in sb and sa[p]["git_blob_sha256"] == sb[p]["git_blob_sha256"]),
            "same_path_changed_blob": sorted(p for p in sa if p in sb and sa[p]["git_blob_sha256"] != sb[p]["git_blob_sha256"]),
            "only_k4_75": sorted(p for p in sa if p not in sb),
            "only_h2t_k4_62": sorted(p for p in sb if p not in sa)}
        report = {
            "status": status,
            "isa": diff(a["isa"], b["isa"]),
            "halt_causes_equal": a["isa"]["halt_causes"] == b["isa"]["halt_causes"],
            "memory_map": diff(a["abi"]["memory_map"], b["abi"]["memory_map"]),
            "abi_other": diff({k: v for k, v in a["abi"].items() if k != "memory_map"},
                              {k: v for k, v in b["abi"].items() if k != "memory_map"}),
            "boot": {"k4_75": a["boot"], "h2t_k4_62": b["boot"]},
            "numeric": diff(a["numeric"], b["numeric"]),
            "top_level_only_k4_75": sorted(set(a) - set(b)),
            "top_level_only_h2t_k4_62": sorted(set(b) - set(a)),
            "registers_equal": a["board"]["expected_registers"] == b["board"]["expected_registers"],
            "fclk0_mhz": [a["board"]["fclk0_mhz"], b["board"]["fclk0_mhz"]],
            "bitstream": [a["board"]["bitstream"]["sha256"], b["board"]["bitstream"]["sha256"]],
            "bitstream_sources": sources,
            "scope_limits_h2t_k4_62": b["scope_limits"]}
        (folder / "diff.json").write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8",
                                          newline="\n")
        result.update(exit=0, counts={key: len(value) for key, value in sources.items()},
                      default_lock_unchanged=True, halt_causes_equal=report["halt_causes_equal"],
                      registers_equal=report["registers_equal"])
    except (OSError, ValueError, KeyError, StopIteration, subprocess.SubprocessError) as error:
        result["error"] = str(error)
    result["files_sha256"] = {path.name: sha(path.read_bytes()) for path in sorted(folder.iterdir())}
    (folder / "receipt.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps({key: result[key] for key in ("run_id", "exit", "error", "counts") if key in result}))
    return result["exit"]


if __name__ == "__main__":
    raise SystemExit(main())
