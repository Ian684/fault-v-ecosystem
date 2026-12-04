"""Check v1 RTL traffic summaries against known workload sizes and matched timing."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
from uuid import uuid4

from run_rtl import ROOT, execute, sha


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("matrix", type=Path)
    cli.add_argument("dma_run", type=Path)
    args = cli.parse_args()
    matrix = json.loads(args.matrix.read_bytes())
    if matrix["exit"]:
        raise ValueError("FaultOS timing matrix did not pass")
    run_id = datetime.now(timezone.utc).strftime("k5-debug-profile-%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    folder = ROOT / "evidence" / run_id
    folder.mkdir()
    cases = [(args.dma_run.resolve(), None, 4, 0)]
    for group in matrix["mixes"].values():
        counts = group["joint_inputs"]
        jobs = 2 * (counts["speech"] + 8) + 3 * (counts["bearing"] + 12)
        for policy in ("round_robin", "priority_aging"):
            timing = group[policy]
            path = ROOT / "evidence" / timing["run_id"] / "receipt.json"
            if sha(path.read_bytes()) != timing["receipt_sha256"]:
                raise ValueError("timing matrix receipt hash differs")
            cases.append((path, timing["cycles"], 0, jobs))
    results = []
    for path, cycles, dma, jobs in cases:
        command = [sys.executable, "-B", str(ROOT / "fv.py"), "debug", "profile", str(path)]
        summary = json.loads(execute(command, folder, path.parent.name))
        for boot in summary["boots"]:
            traffic = boot["word_transactions_full_firmware"]
            if (traffic != {"dma_reads": dma, "dma_writes": dma, "dot4_reads": 4 * jobs, "dot4_writes": jobs}
                    or boot["marker_interval_cycles"] != cycles or boot["cpi"] is not None
                    or boot["mac_active_utilization"] is not None):
                raise ValueError(f"profile does not match the known workload: {path}")
        results.append({"run_id": summary["run_id"], "boots": len(summary["boots"]),
                        "dma_words_each_direction": dma, "dot4_jobs": jobs, "marker_cycles": cycles})
    receipt = {"run_id": run_id, "exit": 0, "checks": results, "verified_rtl_traces": len(results),
               "files_sha256": {p.name: sha(p.read_bytes()) for p in folder.iterdir() if p.is_file()}}
    (folder / "receipt.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(f"{run_id} verified {len(results)} actual RTL logs")


if __name__ == "__main__":
    main()
