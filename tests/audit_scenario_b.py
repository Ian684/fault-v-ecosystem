"""Join portable ONNX, packed firmware, FaultSim and raw v1 RTL observations."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
from struct import unpack
import sys
from uuid import uuid4

from run_rtl import ROOT, sha

sys.path.insert(0, str(ROOT / "packages/fault-lab"))
from release_check import verified_receipt


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--onnx", required=True, type=Path)
    cli.add_argument("--rtl", required=True, type=Path, nargs="+")
    cli.add_argument("--allow-sim-only", action="store_true", help="Audit a partial result when one model has only a FaultSim run")
    args = cli.parse_args()
    run_id = datetime.now(timezone.utc).strftime("k8-scenario-b-audit-%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    out = ROOT / "evidence" / run_id
    out.mkdir()

    def verified(path):
        raw = path.read_bytes()
        return verified_receipt(ROOT / "evidence", path.parent.name, sha(raw), sha, json.loads), sha(raw)

    graph, onnx_digest = verified(args.onnx)
    if graph["exit"]:
        raise ValueError("ONNX verification did not pass")
    outcomes = {}
    for path in args.rtl:
        raw, rtl_digest = verified(path)
        name = raw["model"]
        wanted = graph["models"][name]
        scratch = ROOT / ".tooling" / raw.get("bound_work", raw["run_id"]) / "app"
        model_source = (scratch / "model.c").read_bytes()
        package = (scratch / "firmware.fvp").read_bytes()
        boots = raw.get("rtl_observations", [])
        if (raw["exit"] or (len(boots) != 2 and not (args.allow_sim_only and not boots)) or name in outcomes
                or raw["contract_sha256"] != graph["contract_sha256"] or sha(model_source) != wanted["external_codegen_sha256"]
                or sha(package) != raw["package_sha256"] or raw["model_sha256"] != wanted["native_model_sha256"]
                or raw["input_sha256"] != wanted["input_sha256"] or raw["parameter_sha256"] != wanted["external_parameter_sha256"]):
            raise ValueError(f"ONNX and firmware identity mismatch: {name}")
        logits, predicted = wanted["expected_logits"], wanted["expected_class"]
        observations = []
        for uart in [raw["faultsim"]["uart"], *(boot["uart"] for boot in boots)]:
            *measured, top1, marker = unpack(f"<{len(logits)}iBB", bytes(uart))
            if measured != logits or top1 != predicted or marker != ord("N"):
                raise ValueError(f"UART returned wrong logits, class or completion marker: {name}")
            observations.append({"logits": measured, "class": top1})
        (out / f"{name}.fvp").write_bytes(package)
        outcomes[name] = {"onnx_sha256": wanted["onnx_sha256"], "package_sha256": raw["package_sha256"],
                          "firmware_run": raw["run_id"], "firmware_receipt_sha256": rtl_digest,
                          "faultsim": observations[0], "rtl_boots": observations[1:],
                          "elf_sections": raw["elf_sections"], "lowering": raw["lowering"],
                          "public_compile_command": raw.get("deployment_command")}
    if outcomes.keys() != graph["models"].keys():
        raise ValueError("the two ONNX application domains must both supply genuine RTL results")
    receipt = {"run_id": run_id, "exit": 0, "evidence_level": "SIM",
               "status": "COMPLETE_V1_SIMULATION" if all(row["rtl_boots"] for row in outcomes.values()) else "PARTIAL",
               "scope": f"v1 GPIO and UART simulation; {len(outcomes)} frozen full models on tune inputs",
               "onnx_run": graph["run_id"], "onnx_receipt_sha256": onnx_digest, "models": outcomes,
               "files_sha256": {path.name: sha(path.read_bytes()) for path in out.iterdir()}}
    (out / "receipt.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(run_id)


if __name__ == "__main__":
    main()
