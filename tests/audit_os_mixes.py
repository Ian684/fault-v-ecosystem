"""Validate paired FaultOS timing for all three trained-model workload mixes."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
from uuid import uuid4

from run_os_v1 import MIXES
from run_rtl import ROOT, sha


def sample(path):
    raw = path.read_bytes()
    run = json.loads(raw)
    log = (path.parent / "rtl/xsim.stdout").read_bytes()
    if run["exit"] or len(run["rtl_observations"]) != 2 or sha(log) != run["files_sha256"]["rtl/xsim.stdout"]:
        raise ValueError("incomplete or unverified RTL output")
    markers = [tuple(map(int, row.split()[1:])) for row in log.decode(errors="replace").splitlines()
               if row.startswith("FV_TIMING ")]
    if [(boot, signal) for boot, signal, _ in markers] != [(0, 1), (0, 2), (1, 1), (1, 2)]:
        raise ValueError("invalid timing markers")
    cycles = markers[1][2] - markers[0][2]
    if cycles <= 0 or cycles != markers[3][2] - markers[2][2] or run["kernel_cycles"] != [cycles]:
        raise ValueError("recorded cycles differ from the RTL marker intervals")
    totals = run["joint_inputs_per_model"]
    if type(totals) is int:
        totals = [totals, totals]
    mix = run.get("mix", "balanced")
    if tuple(totals) != MIXES[mix]:
        raise ValueError("model counts differ from the requested mix")
    sections = run["elf_sections"]
    measurement = {"run_id": run["run_id"], "receipt_sha256": sha(raw), "cycles": cycles,
                   "cycles_per_joint_input": cycles / sum(totals), "code_bytes": sections[".text"],
                   "static_ram_bytes": sections.get(".data", 0) + sections.get(".bss", 0),
                   "faultsim_stack_depth_bytes": run["stack_write_depth"]}
    contract = tuple(run[key] for key in ("hardware_commit", "contract_sha256", "models_sha256"))
    parity = tuple(run["standalone_inputs"]), run["independently_checked_dot_jobs"], run["checked_non_ai_dispatches"]
    return (mix, run["policy"]), contract, parity, measurement


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("receipts", nargs=6, type=Path)
    args = cli.parse_args()
    policies = ("round_robin", "priority_aging")
    runs = {}
    for path in args.receipts:
        key, contract, parity, measurement = sample(path)
        if key in runs:
            raise ValueError("duplicate workload and policy")
        runs[key] = contract, parity, measurement
    groups = {}
    for mix, counts in MIXES.items():
        first, second = (runs[mix, policy] for policy in policies)
        if first[:2] != second[:2] or first[0] != runs["balanced", "round_robin"][0]:
            raise ValueError("target, model or workload differs between matched implementations")
        baseline, candidate = first[2], second[2]
        groups[mix] = {"joint_inputs": dict(zip(("speech", "bearing"), counts, strict=True)),
                       "round_robin": baseline, "priority_aging": candidate,
                       "priority_minus_round_robin_cycles": candidate["cycles"] - baseline["cycles"]}
    run_id = datetime.now(timezone.utc).strftime("k4-os-policy-%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    folder = ROOT / "evidence" / run_id
    folder.mkdir()
    receipt = {"run_id": run_id, "exit": 0, "mixes": groups,
               "scope": "Matched joint phase end-to-end cycles. Per-task wait quantiles are outside these captures."}
    (folder / "receipt.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps({mix: item["priority_minus_round_robin_cycles"] for mix, item in groups.items()}))
    print(run_id)


if __name__ == "__main__":
    main()
