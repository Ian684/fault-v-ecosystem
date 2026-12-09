"""Recompile a valid Paderborn network shape and verify independent ONNX logits on v1."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
from struct import pack
import sys
from uuid import uuid4

import numpy as np
import onnx
from onnx import numpy_helper
from onnx.reference import ReferenceEvaluator

from run_rtl import ROOT, execute, load_profile, sha
from run_scenario_b_gpio import simulate, verify_stack
from run_sdk_smoke import module_at
from run_soc_dma import run_rtl


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("reference", type=Path)
    cli.add_argument("sample", type=Path)
    cli.add_argument("--hardware", type=Path, required=True)
    cli.add_argument("--verilator-wsl", required=True)
    args = cli.parse_args()
    run = datetime.now(timezone.utc).strftime("k3-cc-changed-model-%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    work, evidence = ROOT / ".tooling" / run, ROOT / "evidence" / run
    work.mkdir()
    evidence.mkdir()
    profile, lock = load_profile("fv1-asic-core")
    frozen = json.loads(args.reference.read_bytes())["models"]["pu3_gap"]
    source = args.reference.parent / "pu3_gap/model.onnx"
    native_graph = source.read_bytes()
    sample = args.sample.read_bytes()
    if sha(native_graph) != frozen["onnx_sha256"] or sha(sample) != frozen["input_sha256"]:
        raise ValueError("source network or tune window identity differs")
    model = onnx.load_model_from_string(native_graph)
    # Add a fourth output using a distinct weight column, bias and label.
    for tensor in model.graph.initializer:
        if tensor.name == "fc2_weights":
            weights = numpy_helper.to_array(tensor)
            extended = np.column_stack((weights, np.negative(weights[:, 0].astype(np.int16)).clip(-128, 127).astype(np.int8)))
            tensor.CopyFrom(numpy_helper.from_array(extended, tensor.name))
        elif tensor.name == "fc2_bias":
            bias = numpy_helper.to_array(tensor)
            tensor.CopyFrom(numpy_helper.from_array(np.append(bias, np.int32(16384)), tensor.name))
    metadata = next(item for item in model.metadata_props if item.key == "faultv.classes")
    metadata.value = json.dumps([*json.loads(metadata.value), "engineering_extra"], separators=(",", ":"))
    model.graph.output[0].type.tensor_type.shape.dim[1].dim_value = 4
    onnx.checker.check_model(model, full_check=True)
    path = evidence / "changed.onnx"
    path.write_bytes(model.SerializeToString())
    logits, category = ReferenceEvaluator(model).run(None, {"samples": np.frombuffer(sample, dtype=np.int8)[None, None]})
    expected = logits[0].tolist()
    predicted = category.tolist()[0]
    if expected[:3] != frozen["expected_logits"] or predicted != 3:
        raise ValueError("changed shape did not preserve the old logits and distinguish the new class")
    argv = [sys.executable, "-B", str(ROOT / "fv.py"), "cc", "compile", str(path), "--target", profile["id"],
            "--mode", "full", "--input", str(args.sample.resolve()), "--out", str(work / "app"), "--backend", "packed"]
    result = {"run_id": run, "exit": 1, "target": profile["id"], "hardware_commit": profile["hardware_commit"],
              "contract_sha256": lock["contract_sha256"], "evidence_level": "SIM", "onnx_sha256": sha(path.read_bytes()),
              "source_sha256": sha(native_graph), "input_sha256": sha(sample), "expected_logits": expected,
              "expected_class": predicted}
    try:
        deployed = json.loads(execute(argv, evidence, "compile"))
        app = work / "app"
        package = (app / "firmware.fvp").read_bytes()
        sdk = module_at("variant_sdk_firmware", ROOT / "packages/fault-sdk/firmware.py")
        manifest, rom = sdk.inspect(package, profile, lock)
        packet = (app / "uart.bin").read_bytes()
        stream = (app / "gpio-input.bin").read_bytes()
        if sha(package) != deployed["files_sha256"]["firmware.fvp"] or stream[-len(sample):] != sample:
            raise ValueError("generated package or tune payload differs")
        expected_uart = list(pack("<4iBB", *expected, predicted, ord("N")))
        sim = simulate(stream, rom, profile)
        if sim["uart"] != expected_uart or sim["gpio_bits"] != 8 * len(stream):
            raise ValueError("FaultSim did not reproduce changed network output")
        result.update(faultsim=sim, package_sha256=sha(package))
        boot = {"halt": sim["halt"], "output": sim["output"], "uart": expected_uart, "dma": [], "stack_writes": None}
        run_rtl(args, work, profile, lock, packet, [boot] * 2, result, uart_clks=16,
                run_clks=20 * sim["retired"], timing_cases=1, sim_timeout=1800, gpio_payload=stream,
                verilator_wsl=args.verilator_wsl, uart_bytes=len(expected_uart))
        result.update(verify_stack(profile, manifest, result["rtl_stack_ranges"]), exit=0)
        (evidence / "firmware.fvp").write_bytes(package)
    except (KeyError, OSError, ValueError, RuntimeError) as exc:
        result["error"] = str(exc)
    for artifact in (work / "rtl").glob("verilator-*"):
        if artifact.is_file():
            (evidence / artifact.name).write_bytes(artifact.read_bytes())
    result["files_sha256"] = {p.name: sha(p.read_bytes()) for p in evidence.iterdir()}
    (evidence / "receipt.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(run, result.get("error", "changed shape matched both RTL boots"))
    return result["exit"]


if __name__ == "__main__":
    raise SystemExit(main())
