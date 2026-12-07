"""Check packaged linker ranges against the native target memory report."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import sys
from uuid import uuid4

from run_rtl import ROOT, load_profile, sha


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("memory", type=Path)
    cli.add_argument("integration", type=Path)
    args = cli.parse_args()
    memory = json.loads(args.memory.read_bytes())
    integration = json.loads(args.integration.read_bytes())
    if memory["exit"] or integration["exit"] or memory["models"].keys() != integration["models"].keys():
        raise ValueError("expected matching successful model runs")
    profile, lock = load_profile("fv1-asic-core")
    regions = {item["name"]: item for item in profile["memory_map"]}
    result = {}
    for name, build in integration["models"].items():
        bound = memory["models"][name]
        package = args.integration.parent / (name + ".fvp")
        digest = sha(package.read_bytes())
        if (digest != build["package_sha256"] or bound["onnx_sha256"] != build["onnx_sha256"]
                or len(build["rtl_boots"]) != 2):
            raise ValueError(f"model, package, or boot identity differs: {name}")
        argv = [sys.executable, "-B", str(ROOT / "fv.py"), "firmware", "inspect", str(package),
                "--target", profile["id"]]
        manifest = json.loads(subprocess.check_output(argv, timeout=30))
        if manifest["contract_sha256"] != lock["contract_sha256"]:
            raise ValueError("package target differs")
        segments = {item["name"]: item for item in manifest["segments"]}
        if {key: item["size"] for key, item in segments.items()} != build["elf_sections"]:
            raise ValueError("package segment sizes differ from the linked ELF")
        code, data, bss = (segments[key] for key in (".text", ".data", ".bss"))
        dmem, imem = regions["DMEM"], regions["IMEM"]
        limit = dmem["base"] + dmem["size"] - bound["target_memory"]["dmem"]["reserved_stack"]
        end = bss["address"] + bss["size"]
        if (code["address"] < imem["base"] or code["address"] + code["size"] > imem["base"] + imem["size"]
                or data["address"] < dmem["base"] or data["address"] + data["size"] != bss["address"]
                or end > limit):
            raise ValueError(f"linked model range exceeds its partition: {name}")
        result[name] = {"package_sha256": digest, "commands": argv, "segments": manifest["segments"],
                        "dmem_static_headroom": limit - end, "observed_stack_peak": None}
    run = datetime.now(timezone.utc).strftime("k3-cc-linked-memory-%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    folder = ROOT / "evidence" / run
    folder.mkdir()
    raw = (json.dumps(result, indent=2) + "\n").encode()
    (folder / "segments.json").write_bytes(raw)
    receipt = {"run_id": run, "exit": 0, "model_count": len(result),
               "input_receipts_sha256": [sha(path.read_bytes()) for path in (args.memory, args.integration)],
               "files_sha256": {"segments.json": sha(raw)}}
    (folder / "receipt.json").write_bytes((json.dumps(receipt, indent=2) + "\n").encode())
    print(run)


if __name__ == "__main__":
    main()
