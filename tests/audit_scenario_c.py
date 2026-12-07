"""Recompute scenario C software and v1 RTL reports with separate recovery evidence."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
from uuid import uuid4

from run_rtl import ROOT, execute, sha

sys.path.insert(0, str(ROOT / "packages/fault-lab"))
from release_check import verified_receipt


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--workload", type=Path, required=True)
    cli.add_argument("--recovery", type=Path, required=True)
    args = cli.parse_args()

    def verify(path):
        digest = sha(path.read_bytes())
        receipt = verified_receipt(ROOT / "evidence", path.parent.name, digest, sha, json.loads)
        if receipt["exit"] or len(receipt["rtl_observations"]) != 2:
            raise ValueError("expected a successful two-boot v1 RTL receipt")
        return receipt, {"id": receipt["run_id"], "sha256": digest}

    work, work_ref = verify(args.workload)
    recovery, recovery_ref = verify(args.recovery)
    if (work["contract_sha256"] != recovery["contract_sha256"] or not work.get("standalone_inputs")
            or "ownership" not in recovery["scope"]):
        raise ValueError("incompatible runtime or recovery receipt")
    ident = datetime.now(timezone.utc).strftime("k8-scenario-c-audit-%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    folder = ROOT / "evidence" / ident
    folder.mkdir()

    def monitor(view, path, purpose):
        cmd = [sys.executable, "-B", str(ROOT / "fv.py"), "os", view, str(path.resolve())]
        return json.loads(execute(cmd, folder, purpose + "-" + view))

    status, tasks, memory = (monitor(view, args.workload, "workload") for view in ("status", "tasks", "memory"))
    recovery_tasks = monitor("tasks", args.recovery, "recovery")
    spent = tasks["classifier_tasks"]
    if ([item["task"] for item in spent] != ["speech", "bearing"]
            or any(item["standalone_inputs"] <= 0 or item["joint_inputs"] < 128 for item in spent)
            or tasks["non_ai_dispatches_per_boot"] < 1024 or min(status["retirements_by_boot"]) <= 0
            or memory["code_bytes"] <= 0 or memory["faultsim_stack_write_depth_bytes"] > 1024
            or any(item["dma_transactions"] <= 0 or item["dot4_transactions"] <= 0
                   for item in recovery_tasks["traffic_by_boot"])):
        raise ValueError("runtime report is missing an inference, dispatch, capacity or recovery check")
    result = {"run_id": ident, "exit": 0, "evidence_level": "SIM", "scope": "v1 FaultOS RTL workload and separate recovery test",
              "workload": work_ref, "recovery": recovery_ref, "contract_sha256": work["contract_sha256"],
              "tasks": tasks, "memory": memory, "recovery_traffic": recovery_tasks["traffic_by_boot"],
              "files_sha256": {path.name: sha(path.read_bytes()) for path in folder.iterdir()}}
    (folder / "receipt.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(ident)


if __name__ == "__main__":
    main()
