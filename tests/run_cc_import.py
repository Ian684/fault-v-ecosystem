"""Verify the bounded ONNX importer against ONNX's independent reference backend."""
import argparse
from copy import deepcopy
from datetime import datetime, timezone
import json
from pathlib import Path
import random
import subprocess
import sys
from tempfile import TemporaryDirectory
from uuid import uuid4

import numpy as np
import onnx
from onnx import TensorProto, helper, numpy_helper
from onnx.reference import ReferenceEvaluator

from run_rtl import ROOT, execute, sha
from run_sdk_smoke import module_at


SOURCE = "120ffe9a58783030d113740dbda75b5306bb59be:v2/models/speech_pilot/kws10_c/model_flat_s1.json"
PADERBORN = "5d4b26121a855261ff5aa2558f02530b460fa3eb:v2/models/paderborn/pu3_r1/model_flat_s1.json"
SEED = 0xFACC13


def classifier(weights, bias, reverse=False):
    n, m = weights.shape
    nodes = [
        helper.make_node("MatMulInteger", ["features", "weights"], ["products"]),
        helper.make_node("Add", ["bias", "products"] if reverse else ["products", "bias"], ["logits"]),
        helper.make_node("ArgMax", ["logits"], ["class"], axis=1, keepdims=0),
    ]
    graph = helper.make_graph(
        nodes, "bounded_integer_head",
        [helper.make_tensor_value_info("features", TensorProto.INT8, [1, n])],
        [helper.make_tensor_value_info("logits", TensorProto.INT32, [1, m]),
         helper.make_tensor_value_info("class", TensorProto.INT64, [1])],
        [numpy_helper.from_array(weights, "weights"), numpy_helper.from_array(bias, "bias")],
    )
    return helper.make_model(graph, ir_version=9, opset_imports=[helper.make_opsetid("", 13)])


def split_bias(weights, bias):
    part = bias // 4
    graph = classifier(weights, part)
    del graph.graph.node[1:2]
    previous = "products"
    for order in range(4):
        remainder = bias - 3 * part if order == 3 else part
        name = f"bias_{order}"
        if order == 0:
            name = "bias"
        else:
            graph.graph.initializer.append(numpy_helper.from_array(remainder, name))
        target = "logits" if order == 3 else f"bias_sum_{order}"
        graph.graph.node.insert(order + 1, helper.make_node("Add", [previous, name], [target]))
        previous = target
    return graph


def negative_fixtures(model):
    for name in ("dynamic", "shape", "operator", "opset", "external", "tie", "overflow"):
        candidate = onnx.ModelProto()
        candidate.CopyFrom(model)
        graph = candidate.graph
        if name == "dynamic":
            graph.input[0].type.tensor_type.shape.dim[1].dim_param = "features_dynamic"
        elif name == "shape":
            graph.output[0].type.tensor_type.shape.dim[1].dim_value += 1
        elif name == "operator":
            graph.node[-1].op_type = "ArgMin"
        elif name == "opset":
            candidate.opset_import[0].version = 19
        elif name == "external":
            graph.initializer[0].data_location = TensorProto.EXTERNAL
            helper.set_model_props(candidate, {"fixture": "external_data_rejected"})
            graph.initializer[0].external_data.add(key="location", value="../absent.bin")
        elif name == "tie":
            graph.node[-1].attribute.append(helper.make_attribute("select_last_index", 1))
        elif name == "overflow":
            bias = graph.initializer[1]
            bias.raw_data = np.full(tuple(bias.dims), 2**31 - 1, dtype=np.int32).tobytes()
        yield name, candidate


def check(model, width, path, compiler, rng):
    path.write_bytes(model.SerializeToString())
    ir = compiler.import_model(path)
    reference = ReferenceEvaluator(model)
    vectors = [[0] * width, [-128] * width, [127] * width]
    vectors.extend([rng.choices(range(-128, 128), k=width) for _ in range(5)])
    for vector in vectors:
        expected = reference.run(None, {"features": np.asarray([vector], dtype=np.int8)})
        result = compiler.evaluate(ir, vector)
        if any(result[name] != value.reshape(-1).tolist() for name, value in zip(ir["outputs"], expected)):
            raise ValueError("FaultCC integer IR output differs from the ONNX reference")
    return len(vectors)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--hardware", type=Path, required=True)
    args = parser.parse_args()
    compiler = module_at("fault_cc_import", ROOT / "packages/fault-cc/importer.py")
    sys.path.insert(0, str(ROOT / "packages/fault-cc"))
    lowering = module_at("fault_cc_lower", ROOT / "packages/fault-cc/lower_c.py")
    rng = random.Random(SEED)
    stamp = datetime.now(timezone.utc).strftime("k3-cc-import-%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    folder = ROOT / "evidence" / stamp
    folder.mkdir()
    report = {"run_id": stamp, "exit": 1, "seed": SEED, "opset": 13, "onnx_version": onnx.__version__,
              "scope": "Operator IR cross-checks and frozen output-layer weights. Generated test vectors, no accuracy claims."}
    try:
        negatives = {}
        checked = 0
        fixtures = folder / "fixtures"
        fixtures.mkdir()
        with TemporaryDirectory() as directory:
            path = Path(directory) / "matrix.onnx"
            for width in (2, 4, 9, 16):
                for outputs in (2, 4, 7):
                    for reverse in (False, True):
                        weights = np.array(rng.choices(range(-128, 128), k=width * outputs), dtype=np.int8)
                        bias = np.array(rng.choices(range(-1000, 1000), k=outputs), dtype=np.int32)
                        model = classifier(weights.reshape(width, outputs), bias, reverse)
                        case = f"{width}x{outputs}-bias-{int(reverse)}"
                        checked += check(model, width, fixtures / (case + ".onnx"), compiler, rng)
                        for name, invalid in negative_fixtures(model):
                            invalid_path = fixtures / (case + "-" + name + ".onnx")
                            invalid_path.write_bytes(invalid.SerializeToString())
                            try:
                                compiler.import_model(invalid_path)
                            except ValueError:
                                negatives[name] = negatives.get(name, 0) + 1
                            else:
                                raise ValueError(f"negative graph unexpectedly accepted: {name}")
            probe = classifier(np.array([[1, -1], [-2, 2]], dtype=np.int8), np.array([0, 0], dtype=np.int32))
            path.write_bytes(probe.SerializeToString())
            original_ir = compiler.import_model(path)
            original, _ = lowering.lower(original_ir)
            probe.graph.node.append(helper.make_node("Add", ["logits", "bias"], ["unused"]))
            dead_probe = folder / "dead-operation.onnx"
            dead_probe.write_bytes(probe.SerializeToString())
            before_ir = compiler.import_model(dead_probe)
            after, plan = lowering.lower(before_ir)
            if after != original or plan["dead_nodes_removed"] != 1:
                raise ValueError("dead operation altered emitted C")
            after_ir = {**before_ir, "nodes": lowering.allocate(before_ir, "reuse")[0]}
            if after_ir["nodes"] != original_ir["nodes"]:
                raise ValueError("dead-operation elimination changed the live graph")
            kept = folder / "dead-operation-unoptimized.c"
            command = [sys.executable, "-B", str(ROOT / "fv.py"), "cc", "lower", str(dead_probe),
                       "--target", "fv1-asic-core", "--output", str(kept), "--keep-dead-nodes"]
            unoptimized = json.loads(execute(command, folder, "dead-operation-unoptimized"))
            if (unoptimized["lowering"]["dead_node_elimination"] or unoptimized["lowering"]["dead_nodes_removed"]
                    or kept.read_bytes() == after.encode("ascii")):
                raise ValueError("disabling the pass did not retain the dead node in emitted C")
            reference = ReferenceEvaluator(probe)
            pass_vectors = 0
            for left in (-128, -1, 0, 1, 127):
                for right in (-128, -1, 0, 1, 127):
                    vector = [left, right]
                    values = reference.run(None, {"features": np.array([vector], dtype=np.int8)})
                    expected = {name: value.reshape(-1).tolist()
                                for name, value in zip(before_ir["outputs"], values, strict=True)}
                    if any(compiler.evaluate(stage, vector) != expected for stage in (before_ir, after_ir)):
                        raise ValueError("a dead-operation pass stage disagrees with the independent ONNX reference")
                    pass_vectors += 1
            (folder / "dead-operation-pass.json").write_text(
                json.dumps({"before": before_ir, "after": after_ir, "reference_vectors": pass_vectors}, indent=2) + "\n",
                encoding="utf-8", newline="\n")
            probe = classifier(np.array([[1, -1], [-2, 2]], dtype=np.int8), np.zeros(2, dtype=np.int32))
            probe.graph.node[1].output[0] = "biased"
            probe.graph.node[2].input[0] = "biased"
            probe.graph.output[0].name = "products"
            zero_probe = folder / "internal-zero-bias.onnx"
            zero_probe.write_bytes(probe.SerializeToString())
            before_zero = compiler.import_model(zero_probe)
            after_zero = lowering.fold_zero_bias(before_zero)
            _, zero_plan = lowering.lower(before_zero, fold_zeros=True)
            _, unmodified = lowering.lower(original_ir, fold_zeros=True)
            if zero_plan["zero_bias_nodes_removed"] != 1 or unmodified["zero_bias_nodes_removed"] != 0:
                raise ValueError("zero bias pass changed the wrong node set")
            reference = ReferenceEvaluator(probe)
            for left in (-128, -1, 0, 1, 127):
                for right in (-128, -1, 0, 1, 127):
                    vector = [left, right]
                    values = reference.run(None, {"features": np.array([vector], dtype=np.int8)})
                    expected = {name: value.reshape(-1).tolist()
                                for name, value in zip(before_zero["outputs"], values, strict=True)}
                    if any(compiler.evaluate(stage, vector) != expected for stage in (before_zero, after_zero)):
                        raise ValueError("the zero bias pass disagrees with the independent ONNX reference")
            probe.graph.initializer[1].CopyFrom(numpy_helper.from_array(np.array([-1, 1], dtype=np.int32), "bias"))
            nonzero_probe = folder / "internal-nonzero-bias.onnx"
            nonzero_probe.write_bytes(probe.SerializeToString())
            nonzero = compiler.import_model(nonzero_probe)
            if lowering.fold_zero_bias(nonzero)["nodes"] != nonzero["nodes"]:
                raise ValueError("nonzero bias was elided")
            _, changed_class = ReferenceEvaluator(probe).run(None, {"features": np.zeros((1, 2), dtype=np.int8)})
            if changed_class.tolist() != [1] or compiler.evaluate(after_zero, [0, 0])["class"] != [0]:
                raise ValueError("nonzero bias mutation does not distinguish the tested graph")
            (folder / "zero-bias-pass.json").write_text(
                json.dumps({"before": before_zero, "after": after_zero, "reference_vectors": 25}, indent=2) + "\n",
                encoding="utf-8", newline="\n")
            mutations = {}
            wrong_type = deepcopy(after_zero)
            wrong_type["tensors"]["products"]["dtype"] = "i8"
            bad_order = {**after_zero, "nodes": list(reversed(after_zero["nodes"]))}
            missing_output = {**after_zero, "nodes": after_zero["nodes"][:-1]}
            for name, damaged, diagnostic in (
                ("dtype", wrong_type, "shape or type"),
                ("dependency", bad_order, "dependency"),
                ("output", missing_output, "undefined output"),
            ):
                try:
                    lowering.validate_schedule(damaged, damaged["nodes"])
                except ValueError as error:
                    if diagnostic not in str(error):
                        raise
                    mutations[name] = str(error)
                    (folder / f"malformed-ir-{name}.json").write_text(json.dumps(damaged, indent=2) + "\n",
                                                                   encoding="utf-8", newline="\n")
                else:
                    raise ValueError(f"corrupted lowered IR passed validation: {name}")
            oversized = classifier(np.ones((2, 72), dtype=np.int8), np.zeros(72, dtype=np.int32))
            path.write_bytes(oversized.SerializeToString())
            try:
                lowering.lower(compiler.import_model(path))
            except ValueError as error:
                if "stack budget" not in str(error):
                    raise
            else:
                raise ValueError("lowering ignored intermediate array budget")
        domains = {}
        storage = {}
        for name, pinned in (("speech", SOURCE), ("paderborn", PADERBORN)):
            raw = subprocess.check_output(["git", "-C", str(args.hardware), "show", pinned])
            head = json.loads(raw)["fc2"]
            weights = np.asarray(head["weight"], dtype=np.int8).T.copy()
            bias = np.asarray(head["bias"], dtype=np.int32)
            path = folder / f"{name}_flat_head.onnx"
            count = check(classifier(weights, bias), weights.shape[0], path, compiler, rng)
            ir = json.loads(execute([sys.executable, "-B", str(ROOT / "fv.py"), "cc", "inspect", str(path),
                                     "--target", "fv1-asic-core"], folder, f"inspect-{name}"))
            if ir["source_sha256"] != sha(path.read_bytes()) or len(ir["nodes"]) != 3:
                raise ValueError("FaultCC CLI did not return the imported graph identity")
            domains[name] = {"vectors": count, "export_sha256": sha(raw), "source": pinned}
            variant = folder / f"{name}_bias_chain.onnx"
            variant_count = check(split_bias(weights, bias), weights.shape[0], variant, compiler, rng)
            changed = compiler.import_model(variant)
            for src in ([0] * len(weights), list(range(len(weights)))):
                if compiler.evaluate(ir, src) != compiler.evaluate(changed, src):
                    raise ValueError("split bias does not preserve the reference head")
            _, seq = lowering.lower(changed, "sequential")
            _, reuse = lowering.lower(changed, "reuse")
            if reuse["temporary_stack_bytes"] >= seq["temporary_stack_bytes"]:
                raise ValueError("workspace reuse did not reduce the live case")
            storage[name] = {"reference_vectors": variant_count,
                             "sequential_bytes": seq["temporary_stack_bytes"],
                             "reuse_bytes": reuse["temporary_stack_bytes"]}
        distinct = len({sha(item.read_bytes()) for item in fixtures.glob("*.onnx")})
        if distinct != 192 or checked != 192 or sum(negatives.values()) != 168:
            raise ValueError("ONNX fixture matrix was incomplete")
        report.update(exit=0, legal_graphs=24, distinct_fixtures=distinct, fixture_vectors=checked, negative_graphs=negatives,
                      real_export_heads=domains, dead_op_elision_verified=True, pass_reference_vectors=pass_vectors,
                      zero_bias_reference_vectors=25, rejected_ir_mutations=mutations,
                      stack_budget_negative_control=True,
                      storage_comparison=storage,
                      importer_sha256=sha((ROOT / "packages/fault-cc/importer.py").read_bytes()))
    except (OSError, RuntimeError, ValueError, KeyError) as error:
        report["error"] = str(error)
    report["files_sha256"] = {p.relative_to(folder).as_posix(): sha(p.read_bytes())
                              for p in sorted(folder.rglob("*")) if p.is_file()}
    (folder / "receipt.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps(report, indent=2))
    return report["exit"]


if __name__ == "__main__":
    raise SystemExit(main())
