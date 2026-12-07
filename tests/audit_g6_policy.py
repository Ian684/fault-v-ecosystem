"""Independently recompute the measured G6 policy subsets from archived RTL markers."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import re
from statistics import mean, median
from uuid import uuid4

from run_rtl import ROOT, hardware_blob, sha

PIN = "072a43f3a1f33f589c3a7bce1f5848f851a5d9bb"
POLICIES = {"plain": "ALWAYS_FULL", "full": "CERT_FULL", "cls": "FIXED_CLASS"}


def measure(raw):
    log = raw.decode("utf-8")
    if len(re.findall(r"^ALL PASS commands=", log, re.M)) != 1:
        raise ValueError("expected one successful RTL terminal")
    markers = {}
    for tag, window, cycles in re.findall(r"^MARK (plain|full|cls)(\d+) cycles=(\d+)\s*$", log, re.M):
        key = tag, int(window)
        if key in markers or int(cycles) < 1:
            raise ValueError("invalid or duplicate measurement")
        markers[key] = int(cycles)
    states = {int(window): int(value, 16) for window, value in re.findall(r"^STAT hop(\d+) ([\da-f]+)\s*$", log, re.M)}
    groups = {tag: {window: value for (kind, window), value in markers.items() if kind == tag} for tag in POLICIES}
    if not all(groups.values()) or set(groups["cls"]) - states.keys():
        raise ValueError("missing policy observations or class-only status")
    windows = [window for samples in groups.values() for window in samples]
    if len(windows) != len(set(windows)):
        raise ValueError("same window appears under more than one measured strategy")
    head = {name: median(groups[tag].values()) for tag, name in POLICIES.items()}
    # Replay the recorded heuristic with an explicit proxy for an unmeasured policy/window pair.
    prev_early = False
    simulated = []
    early = 0
    for window, cost in sorted(groups["cls"].items()):
        simulated.append(cost if prev_early else head["ALWAYS_FULL"])
        prev_early = bool(states[window] & 8)
        early += prev_early
    head["DYNAMIC"] = mean(simulated)
    return head, early, {POLICIES[tag]: len(samples) for tag, samples in groups.items()}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--hardware", required=True, type=Path)
    args = cli.parse_args()
    def blob(name):
        return hardware_blob(args.hardware, PIN, "v2/evidence/" + name)
    original = blob("g6/policy.json")
    archived = json.loads(original)
    baseline = blob("g5/stream/seq_sp_p1.log")
    base = 14590
    if len(re.findall(rb"^MARK [AZ]_hop\d+ cycles=14590\s*$", baseline, re.M)) < 2:
        raise ValueError("G5 baseline cycle markers missing")
    files = {"original-policy.json": original, "baseline-g5.log": baseline}
    evidence = {}
    for key, filename in (("pair", "seq_cr_p1.log"), ("class", "seq_cr_p1_c1.log")):
        raw = (args.hardware / "v2/verify/state" / filename).read_bytes()
        files[filename] = raw
        head, early, counts = measure(raw)
        hop = {name: base - head["ALWAYS_FULL"] + cycles for name, cycles in head.items()}
        speedup = {name: round(base / cycles, 4) for name, cycles in hop.items()}
        row = archived[key]
        if (any(row["head_cycles"][k] != v for k, v in head.items())
                or any(row["hop_cycles"][k] != v or row["speedup_vs_always_full_hop"][k] != speedup[k]
                       for k, v in hop.items())
                or row["class_windows"] != counts["FIXED_CLASS"] or early != row["early_exits"]):
            raise ValueError(f"candidate RTL logs differ from the pinned aggregate: {key}")
        evidence[key] = {"head_cycles": head, "derived_hop_cycles": hop, "derived_speedup": speedup,
                         "measured_window_counts": counts, "early_exits": early}
    run = datetime.now(timezone.utc).strftime("k8-g6-policy-audit-%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    out = ROOT / "evidence" / run
    out.mkdir()
    for name, raw in files.items():
        (out / name).write_bytes(raw)
    receipt = {"run_id": run, "exit": 0, "upstream_summary_commit": PIN,
               "scope": "Working-archive RTL markers reconciled with pinned G6 speech-tune statistics; no formal paired claim",
               "schemes": evidence, "files_sha256": {name: sha(raw) for name, raw in files.items()}}
    (out / "receipt.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="ascii", newline="\n")
    print(run, evidence)


if __name__ == "__main__":
    main()
