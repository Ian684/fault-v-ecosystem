"""Check packaged linker ranges against the native target memory report."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import sys
from uuid import uuid4

from run_rtl import ROOT, load_profile, sha
from run_scenario_b_gpio import verify_stack


def raw_stack(path, receipt, filename):
    log = (path.parent / filename).read_bytes()
    if sha(log) != receipt["files_sha256"][filename]:
        raise ValueError(f"stack observation log changed: {path}")
    markers = [line.split() for line in log.decode().splitlines() if line.startswith("FV_STACK_RANGE ")]
    if [record[1] for record in markers] != ["0", "1"]:
        raise ValueError(f"missing or out-of-order raw stack range: {path}")
    ranges = [[int(value, 16) for value in record[2:]] for record in markers]
    if ranges != receipt["rtl_stack_ranges"]:
        raise ValueError(f"raw stack range differs from the receipt: {path}")
    return ranges


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("memory", type=Path)
    cli.add_argument("integration", type=Path)
    cli.add_argument("--deployment", type=Path, action="append", default=[])
    cli.add_argument("--stack", type=Path, action="append", default=[])
    args = cli.parse_args()
    memory = json.loads(args.memory.read_bytes())
    integration = json.loads(args.integration.read_bytes())
    if memory["exit"] or integration["exit"] or not integration["models"].keys() <= memory["models"].keys():
        raise ValueError("expected matching successful model runs")
    profile, lock = load_profile("fv1-asic-core")
    regions = {item["name"]: item for item in profile["memory_map"]}
    result = {}
    models = {name: (build, args.integration.parent / (name + ".fvp"))
              for name, build in integration["models"].items()}
    measurements = {}
    for path in args.deployment:
        build = json.loads(path.read_bytes())
        name = build["model"]
        if build["exit"] or name in models or name not in memory["models"]:
            raise ValueError(f"unexpected or unsuccessful deployment: {name}")
        models[name] = build, path.parent / "firmware.fvp"
        measurements[name] = raw_stack(path, build, "rtl-verilator-run.stdout")
    for path in args.stack:
        raw = path.read_bytes()
        measure = json.loads(raw)
        name = measure["model"]
        if (measure["exit"] or name not in models or name in measurements
                or measure["hardware_commit"] != profile["hardware_commit"]
                or measure["contract_sha256"] != lock["contract_sha256"]
                or measure["package_sha256"] != models[name][0]["package_sha256"]
                or measure["integration_sha256"] != sha(args.integration.read_bytes())):
            raise ValueError(f"stack observation differs from the linked run: {name}")
        measurements[name] = raw_stack(path, measure, "verilator-run.stdout")
    for name, (build, package) in models.items():
        bound = memory["models"][name]
        digest = sha(package.read_bytes())
        if "rtl_boots" in build:
            matches = bound["onnx_sha256"] == build["onnx_sha256"] and len(build["rtl_boots"]) == 2
        else:
            matches = (bound["native_model_sha256"] == build["model_sha256"]
                       and bound["input_sha256"] == build["input_sha256"]
                       and bound["external_parameter_sha256"] == build["parameter_sha256"]
                       and build["compared_rtl_boots"] == 2)
        if digest != build["package_sha256"] or not matches:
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
        ranges = measurements.get(name)
        stack_peak = verify_stack(profile, manifest, ranges)["observed_stack_peak"] if ranges else None
        result[name] = {"package_sha256": digest, "commands": argv, "segments": manifest["segments"],
                        "dmem_static_headroom": limit - end, "observed_stack_peak": stack_peak}
    run = datetime.now(timezone.utc).strftime("k3-cc-linked-memory-%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    folder = ROOT / "evidence" / run
    folder.mkdir()
    raw = (json.dumps(result, indent=2) + "\n").encode()
    (folder / "segments.json").write_bytes(raw)
    receipt = {"run_id": run, "exit": 0, "model_count": len(result), "evidence_level": "SIM",
               "target": profile["id"], "hardware_commit": profile["hardware_commit"],
               "contract_sha256": lock["contract_sha256"],
               "input_receipts_sha256": [sha(path.read_bytes())
                                         for path in (args.memory, args.integration, *args.deployment, *args.stack)],
               "files_sha256": {"segments.json": sha(raw)}}
    (folder / "receipt.json").write_bytes((json.dumps(receipt, indent=2) + "\n").encode())
    print(run)


if __name__ == "__main__":
    main()
