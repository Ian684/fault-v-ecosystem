"""Recompute ready-queue waiting from two real RTL boots per mix and policy."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
from uuid import uuid4

from run_os_v1 import MIXES
from run_rtl import ROOT, sha
from run_soc_dma import normalize_verilator_boots

TASKS = ("speech", "bearing", "monitor")
POLICIES = ("round_robin", "priority_aging")


def replay(markers, policy):
    waits = [[], [], []]
    ages = [0, 0, 0]
    cursor = 0
    for encoded_ready, encoded_selected in zip(markers[::2], markers[1::2], strict=True):
        if not 9 <= encoded_ready <= 15 or not 4 <= encoded_selected <= 6:
            raise ValueError("malformed ready/selected marker pair")
        ready = [slot for slot in range(len(TASKS)) if encoded_ready & (1 << slot)]
        selected = encoded_selected - 4
        winner = min(ready, key=lambda slot: (
            -((1 if slot == 1 else 0) + min(255, ages[slot])) if policy == "priority_aging" else 0,
            (slot - cursor) % 4,
        ))
        if winner != selected:
            raise ValueError(f"{policy} selected {selected}, expected {winner} from {ready}")
        waits[selected].append(ages[selected])
        ages[selected] = 0
        for slot in ready:
            if slot != selected:
                ages[slot] += 1
        cursor = (selected + 1) % 4
    if any(ages) or any(not samples for samples in waits) or len(waits[2]) != 1024:
        raise ValueError("scheduler trace is incomplete")
    result = {}
    for task, values in zip(TASKS, waits, strict=True):
        ordered = sorted(values)
        result[task] = {"dispatches": len(values), "p50": ordered[(50 * len(values) - 1) // 100],
                        "p95": ordered[(95 * len(values) - 1) // 100], "max": ordered[-1]}
    return result


def read(path):
    raw = path.read_bytes()
    receipt = json.loads(raw)
    if receipt["exit"] != 0 or len(receipt["rtl_observations"]) != 2:
        raise ValueError(f"unsuccessful scheduler run: {path}")
    names = ("rtl/verilator-run.stdout", "faultsim-schedule.json")
    raw_log, simulation = ((path.parent / name).read_bytes() for name in names)
    for name, artifact in zip(names, (raw_log, simulation), strict=True):
        if receipt["files_sha256"][name] != sha(artifact):
            raise ValueError(f"scheduler trace failed hash check: {name}")
    boots = [[], []]
    for line in normalize_verilator_boots(raw_log.decode()).splitlines():
        if line.startswith("FV_SCHEDULE "):
            _, boot, marker = line.split()
            boots[int(boot)].append(int(marker))
    expected = json.loads(simulation)
    if (boots != [expected, expected] or not expected
            or len(expected) != 2 * receipt["scheduler_trace"]["dispatches_per_boot"]):
        raise ValueError(f"RTL boots and FaultSim dispatches differ: {path}")
    mix, policy = receipt["mix"], receipt["policy"]
    if tuple(receipt["joint_inputs_per_model"]) != MIXES[mix] or policy not in POLICIES:
        raise ValueError(f"unexpected workload or policy: {path}")
    common = tuple(receipt[key] for key in ("hardware_commit", "contract_sha256", "models_sha256"))
    parity = tuple(receipt[key] for key in ("standalone_inputs", "independently_checked_dot_jobs",
                                           "checked_non_ai_dispatches"))
    return (mix, policy), common, parity, {"run_id": receipt["run_id"], "receipt_sha256": sha(raw),
                                          "ready_wait_dispatches": replay(expected, policy)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("receipts", type=Path, nargs=6)
    args = parser.parse_args()
    records = {}
    for path in args.receipts:
        key, common, parity, statistics = read(path)
        if key in records:
            raise ValueError(f"duplicate scheduler run: {key}")
        records[key] = common, parity, statistics
    groups = {}
    for mix in MIXES:
        baseline, candidate = (records[mix, policy] for policy in POLICIES)
        if baseline[:2] != candidate[:2] or baseline[0] != records["balanced", "round_robin"][0]:
            raise ValueError("mismatched target, models or work outputs")
        groups[mix] = dict(zip(POLICIES, (baseline[2], candidate[2]), strict=True))
    run_id = datetime.now(timezone.utc).strftime("k4-os-wait-audit-%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    folder = ROOT / "evidence" / run_id
    folder.mkdir()
    result = {"run_id": run_id, "exit": 0, "evidence_level": "SIM", "mixes": groups,
              "scope": "Nearest-rank quantiles of other dispatches while READY. Excludes engine waits and elapsed cycles."}
    (folder / "receipt.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(run_id)


if __name__ == "__main__":
    main()
