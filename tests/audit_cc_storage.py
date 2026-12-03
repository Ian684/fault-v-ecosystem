"""Compare matched RTL runs for sequential and reused compiler workspaces."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
from uuid import uuid4

from run_rtl import ROOT, load_profile, sha


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--pair", nargs=3, metavar=("LABEL", "SEQUENTIAL_RECEIPT", "REUSE_RECEIPT"),
                     action="append", required=True)
    args = cli.parse_args()
    profile, lock = load_profile("fv1-asic-core")
    memory = next(item for item in profile["memory_map"] if item["name"] == "DMEM")
    stack_top = memory["base"] + memory["size"]
    rows, source = {}, {}
    for label, first, second in args.pair:
        details = {}
        for mode, path in (("sequential", Path(first)), ("reuse", Path(second))):
            raw = path.read_bytes()
            receipt = json.loads(raw)
            if (receipt["exit"] or receipt["lowering"]["workspace"]["mode"] != mode
                    or receipt["contract_sha256"] != lock["contract_sha256"]
                    or len(receipt["rtl_observations"]) != 2):
                raise ValueError(f"unsupported workspace measurement: {path}")
            depths = [stack_top - min(addr for addr, _ in boot["stack_writes"])
                      for boot in receipt["rtl_observations"]]
            if depths != [receipt["stack_write_depth"]] * 2:
                raise ValueError("RTL stack writes disagree with the recorded depth")
            details[mode] = {"model_sha256": receipt["model_sha256"],
                             "test_sha256": receipt["files_sha256"]["app/main.c"],
                             "scalar_checks_per_boot": receipt["compare_scalar_outputs_per_boot"],
                             "planned_temporary_bytes": receipt["lowering"]["workspace"]["peak_bytes"],
                            "observed_stack_write_depth": depths[0], "elf_sections": receipt["elf_sections"],
                            "rtl_cycles_per_vector": receipt.get("kernel_cycles"),
                             "functional_retirements": receipt["sim_retires"]}
            source[f"{label}-{mode}"] = {"run_id": receipt["run_id"], "sha256": sha(raw)}
        for field in ("model_sha256", "test_sha256", "scalar_checks_per_boot"):
            if details["sequential"][field] != details["reuse"][field]:
                raise ValueError(f"workspace runs have different {field}")
        rows[label] = details
    run_id = datetime.now(timezone.utc).strftime("k3-cc-storage-%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    folder = ROOT / "evidence" / run_id
    folder.mkdir()
    result = {"run_id": run_id, "exit": 0, "scope": "Compiler stack workspace and RTL-observed deepest stack store.",
              "target": profile["id"], "contract_sha256": lock["contract_sha256"], "sources": source, "pairs": rows}
    (folder / "receipt.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
