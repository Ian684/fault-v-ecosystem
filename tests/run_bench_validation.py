"""Check the benchmark gate against a recorded RTL pair and negative fixtures."""
import json
from pathlib import Path
import re
import subprocess
import sys
from datetime import datetime, timezone
from uuid import uuid4

from run_rtl import ROOT, sha

RUNS = {"round_robin": "k4-os-v1-20261204T100346Z-5c0809f7",
        "priority_aging": "k4-os-v1-20261204T100611Z-7baf9000"}


def write_json(path, data):
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8", newline="\n")
    return path


def main():
    run = datetime.now(timezone.utc).strftime("k5-bench-validation-%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    folder = ROOT / "evidence" / run
    folder.mkdir()
    bench = (ROOT / "tests/rtl/tb_soc_dma.sv").read_text()
    if not re.search(r"`timescale\s+1ns/", bench):
        raise ValueError("unsupported bench time unit")
    toggles_ns = int(re.search(r"always\s+#(\d+)\s+clk=~clk;", bench)[1])
    emit = [sys.executable, "-B", str(ROOT / "fv.py")]
    manifests = []
    for policy, run_id in RUNS.items():
        original = ROOT / "evidence" / run_id / "receipt.json"
        receipt = json.loads(original.read_bytes())
        profile = json.loads(subprocess.check_output([*emit, "debug", "profile", str(original)], cwd=ROOT))
        artifact = write_json(folder / (policy + "-profile.json"), profile)
        files = receipt["files_sha256"]
        manifest = {
            "schema_version": "fault-v-benchmark/1",
            "source_run_id": run_id,
            "hardware_commit": receipt["hardware_commit"], "contract_sha256": receipt["contract_sha256"],
            "firmware_sha256": receipt["firmware_sha256"], "model_sha256": receipt["models_sha256"],
            "input_manifest_sha256": files["models.h"], "preprocessing_sha256": files["models.h"],
            "initial_state_sha256": files["initial-data.bin"], "build_config_sha256": files["link-firmware.json"],
            "backend": "rtl", "evidence_level": "SIM", "boundary": "L2", "metric": "latency", "unit": "cycles",
            "precision": "INT8", "output_contract": "exact logits and argmax",
            "memory_system": "pinned v1 ASIC SoC SRAM RTL", "node": "not applicable to functional RTL",
            "pvt": "not applied to functional RTL", "clock_hz": 10**9 // (2 * toggles_ns),
            "area_scope": "not measured", "sram_accounting": "not measured",
            "artifact": {"path": artifact.name, "sha256": sha(artifact.read_bytes())}, "warmups": 0,
            "measurements": [{"pair_id": f"boot-{i}", "status": "passed", "value": item["marker_interval_cycles"]}
                             for i, item in enumerate(profile["boots"])],
        }
        manifests.append(write_json(folder / (policy + ".json"), manifest))
    compared = subprocess.run([*emit, "lab", "bench", *map(str, manifests)], cwd=ROOT, capture_output=True, check=True)
    (folder / "compare.stdout").write_bytes(compared.stdout)
    actual = json.loads(compared.stdout)
    if actual["status"] != "LIMITED" or actual["matched_passes"] != 2:
        raise ValueError("recorded engineering pair unexpectedly met formal readiness")
    fields = [
        ("boundary", "L3"), ("precision", "INT4"), ("output_contract", "class only"),
        ("clock_hz", 50_000_000), ("memory_system", "DDR"), ("node", "different node"),
        ("pvt", "different corner"), ("area_scope", "macro included"),
        ("sram_accounting", "macro excluded"), ("model_sha256", "0" * 64),
        ("evidence_level", "BOARD_MEASURED"), ("contract_sha256", None),
        ("artifact", {"path": "priority_aging-profile.json", "sha256": "0" * 64}),
        ("measurements", [{"pair_id": "boot-0", "status": "passed", "value": 1}] * 2),
    ]
    right = json.loads(manifests[1].read_bytes())
    rejected = []
    for field, value in fields:
        invalid = write_json(folder / ("negative-" + field + ".json"), {**right, field: value})
        result = subprocess.run([*emit, "lab", "bench", str(manifests[0]), str(invalid)], cwd=ROOT,
                                capture_output=True, check=False)
        (folder / ("negative-" + field + ".log")).write_bytes(result.stdout + result.stderr)
        if result.returncode != 1:
            raise ValueError(f"control was accepted: {field}")
        if result.stdout and json.loads(result.stdout)["status"] != "INCOMPARABLE":
            raise ValueError(f"control did not report an incompatibility: {field}")
        rejected.append(field)
    result = {"run_id": run, "exit": 0, "source_runs": RUNS, "real_pair": actual,
              "rejected_controls": rejected,
              "files_sha256": {path.name: sha(path.read_bytes()) for path in folder.iterdir() if path.is_file()}}
    write_json(folder / "receipt.json", result)
    print(json.dumps({key: value for key, value in result.items() if key != "files_sha256"}))


if __name__ == "__main__":
    main()
