"""Bind the live native ONNX compiler to the frozen model and lab firmware source."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import sys
from uuid import uuid4

import numpy as np
import onnx
from onnx.reference import ReferenceEvaluator

from run_rtl import ROOT, execute, hardware_blob, load_profile, sha
from run_scenario_b_gpio import FREEZES, prepare

sys.path.insert(0, str(ROOT / "packages/fault-cc"))
import native
import native_onnx


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--hardware", type=Path, required=True)
    args = cli.parse_args()
    run_id = datetime.now(timezone.utc).strftime("k8-scenario-b-onnx-%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    folder = ROOT / "evidence" / run_id
    folder.mkdir()
    profile, lock = load_profile("fv1-asic-core")
    scratch_size = next(row["size"] for row in profile["memory_map"] if row["name"] == "scratch")
    dmem_size = next(row["size"] for row in profile["memory_map"] if row["name"] == "DMEM")
    result = {"run_id": run_id, "exit": 1, "scope": "Standard ONNX, pinned cold tune windows, host reference and deterministic C",
              "contract_sha256": lock["contract_sha256"], "models": {}}
    try:
        for name, manifest in FREEZES.items():
            work = folder / name
            work.mkdir()
            original, expected, plan, parameters, sample = prepare(args.hardware, name, work, profile)
            frozen = json.loads(hardware_blob(args.hardware, original["commit"], f"v2/models/manifests/{manifest}"))
            model_path = frozen["models"][name]["model"]
            raw = hardware_blob(args.hardware, original["commit"], f"v2/{model_path}")
            ir = native.parse(json.loads(raw), sha(raw))
            graph = work / "model.onnx"
            native_input = ROOT / ".tooling" / f"{run_id}-{name}.json"
            native_input.write_bytes(raw)
            export_command = [sys.executable, "-B", str(ROOT / "fv.py"), "cc", "export-onnx", str(native_input),
                              "--output", str(graph)]
            exported = json.loads(execute(export_command, work, "onnx-export"))
            if exported["model_sha256"] != sha(raw) or exported["onnx_sha256"] != sha(graph.read_bytes()):
                raise ValueError("CLI export did not preserve the requested input identity")
            encoded = onnx.load_model(graph, load_external_data=False)
            output, label = ReferenceEvaluator(encoded).run(None, {"samples": np.frombuffer(sample, dtype=np.int8)[None, None]})
            if output.tolist() != [expected["logits"]] or label.tolist() != [expected["class"]]:
                raise ValueError(f"ONNX interpreter did not match the frozen native oracle for {name}: {output}, {label}")
            cli_command = [sys.executable, "-B", str(ROOT / "fv.py"), "cc", "lower", str(graph), "--format", "native-onnx",
                           "--target", "fv1-asic-core", "--output", str(work / "lowered.c")]
            stdout = json.loads(execute(cli_command, work, "onnx-lower"))
            native_source, _ = native.lower(ir)
            emitted, decoded_plan, decoded_parameters = native.lower_external(native_onnx.import_model(graph), scratch_size)
            if (stdout["source_sha256"] != sha(graph.read_bytes()) or (work / "lowered.c").read_bytes() != native_source.encode("ascii")
                    or (work / "model.c").read_bytes() != emitted.encode("ascii")
                    or plan != decoded_plan or decoded_parameters != parameters):
                raise ValueError("canonical ONNX round trip changed native code, parameters or memory plan")
            if not stdout["lowering"]["target_memory"]["minimum_fits"]:
                rejected_output = work / "over-budget.c"
                strict_command = [*cli_command[:-1], str(rejected_output), "--enforce-target-memory"]
                proc = subprocess.run(strict_command, capture_output=True, timeout=30)
                (work / "over-budget.stderr").write_bytes(proc.stderr)
                if proc.returncode != 1 or b"exceed target" not in proc.stderr or rejected_output.exists():
                    raise ValueError("strict native lowering accepted a target capacity violation")
            memory = native.check_target_memory(decoded_plan, scratch_size, dmem_size)
            sizes = [layer["taps"] * layer["input_channels"] for layer in ir["convs"]]
            sizes.append(ir["frames"] * ir["convs"][-1]["channels"])
            if (decoded_plan["ring_sizes"] != sizes
                    or decoded_plan["ring_offsets"] != [sum(sizes[:i]) for i in range(len(sizes))]
                    or memory["scratch"]["rings"] != sum(sizes)
                    or memory["dmem"]["parameter_bytes"] + memory["scratch"]["staged_weights"] != len(parameters)):
                raise ValueError("target memory map differs from independent shape and payload counts")
            for scratch_limit, dmem_limit, diagnostic in (
                (sum(sizes) + memory["scratch"]["staged_weights"] - 1, dmem_size, "scratch SRAM"),
                (scratch_size, dmem_size - memory["dmem"]["unassigned_bytes"] - 1, "target DMEM"),
            ):
                try:
                    native.check_target_memory(decoded_plan, scratch_limit, dmem_limit)
                except ValueError as error:
                    if diagnostic not in str(error):
                        raise
                else:
                    raise ValueError("model accepted above target memory capacity")
            mutated = onnx.ModelProto()
            mutated.CopyFrom(encoded)
            target = next(item for item in mutated.graph.initializer if item.name == "conv0_half")
            target.raw_data = (0).to_bytes(8, "little")
            broken = work / "wrong-rounding.onnx"
            broken.write_bytes(mutated.SerializeToString())
            try:
                native_onnx.import_model(broken)
            except ValueError:
                pass
            else:
                raise ValueError("canonical importer accepted a conflicting rounding parameter")
            rejected = {}
            for case, diagnostic in (
                ("external", "external tensor data"), ("huge-shape", "oversized initializer shape"),
                ("wrong-type", "unsupported initializer type"), ("short-payload", "invalid initializer payload"),
                ("duplicate-initializer", "duplicate native ONNX"),
                ("dynamic-input", "requires a fixed INT8"),
            ):
                candidate = onnx.ModelProto()
                candidate.CopyFrom(encoded)
                tensor = candidate.graph.initializer[0]
                if case == "external":
                    tensor.external_data.add(key="location", value="../external.bin")
                    tensor.data_location = onnx.TensorProto.EXTERNAL
                elif case == "huge-shape":
                    tensor.dims.extend([1 << 30])
                elif case == "wrong-type":
                    tensor.data_type = onnx.TensorProto.STRING
                elif case == "short-payload":
                    tensor.raw_data = b"\x01"
                elif case == "duplicate-initializer":
                    candidate.graph.initializer.append(tensor)
                else:
                    candidate.graph.input[0].type.tensor_type.shape.dim[2].dim_param = "window"
                malformed = work / (case + ".onnx")
                malformed.write_bytes(candidate.SerializeToString())
                try:
                    native_onnx.import_model(malformed)
                except ValueError as error:
                    if diagnostic not in str(error):
                        raise
                    rejected[case] = str(error)
                else:
                    raise ValueError(f"canonical importer accepted {case}")
            result["models"][name] = {"native_model_sha256": sha(raw), "onnx_sha256": sha(graph.read_bytes()),
                                      "portable_node_count": len(encoded.graph.node), "expected_logits": expected["logits"],
                                      "expected_class": expected["class"], "input_sha256": sha(sample),
                                      "external_codegen_sha256": sha(emitted.encode("ascii")),
                                      "external_parameter_sha256": sha(parameters), "rounding_mutation_rejected": True,
                                      "rejected_initializers": rejected, "target_memory": memory,
                                      "memory_limit_rejections": ["scratch SRAM", "target DMEM"]}
        result["exit"] = 0
    except (OSError, ValueError, RuntimeError, KeyError, onnx.checker.ValidationError) as exc:
        result["error"] = str(exc)
    result["files_sha256"] = {path.relative_to(folder).as_posix(): sha(path.read_bytes())
                               for path in folder.rglob("*") if path.is_file()}
    (folder / "receipt.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps({key: result[key] for key in ("run_id", "exit", "error") if key in result}))
    return result["exit"]


if __name__ == "__main__":
    raise SystemExit(main())
