"""Audit every FaultCC graph pass: independent before/after checks, determinism and known mutations.

Passes: requantization-scale folding (importer), zero-bias folding and dead-node elimination (lowering).
For each pass the typed schedule is validated before and after, the IR is evaluated before and after
against the ONNX reference evaluator, the serialized IR is compared across two fresh processes, the
disable option leaves the schedule unchanged, and a deliberately broken variant of the pass must be
rejected by those same checks.
"""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import random
import subprocess
import sys
from uuid import uuid4

import numpy as np
import onnx
from onnx import TensorProto, helper, numpy_helper
from onnx.reference import ReferenceEvaluator

from run_rtl import ROOT, sha
from run_sdk_smoke import module_at

importer = module_at("faultcc_pass_importer", ROOT / "packages/fault-cc/importer.py")
sys.path.insert(0, str(ROOT / "packages/fault-cc"))
lower_c = module_at("faultcc_pass_lower", ROOT / "packages/fault-cc/lower_c.py")
workspace = module_at("faultcc_pass_workspace", ROOT / "packages/fault-cc/workspace.py")
ARCHIVED = ("k3-cc-import-20261203T133248Z-5120b8e2", ("speech_flat_head.onnx", "paderborn_flat_head.onnx"))


def random_graph(rng, index):
    """A legal integer graph with optional requantized stage, split biases and a dead branch."""
    n, m = rng.randint(2, 12), rng.randint(2, 6)
    feature_width = n
    quantized = index % 2 == 1
    constants, nodes = [], []
    source = "features"
    if quantized:
        hidden = rng.randint(2, 8)
        constants += [numpy_helper.from_array(np.array(rng.choice([0.5, 0.25, 0.125]), dtype=np.float32), "scale"),
                      numpy_helper.from_array(np.array(1.0, dtype=np.float32), "one"),
                      numpy_helper.from_array(np.array(0, dtype=np.int8), "zero"),
                      numpy_helper.from_array(np.array([[rng.randint(-8, 8) for _ in range(hidden)] for _ in range(n)],
                                                       dtype=np.int8), "pre")]
        nodes.append(helper.make_node("QLinearMatMul", ["features", "scale", "zero", "pre", "one", "zero", "one", "zero"],
                                      ["activation"]))
        source, n = "activation", hidden
    constants.append(numpy_helper.from_array(np.array([[rng.randint(-20, 20) for _ in range(m)] for _ in range(n)],
                                                      dtype=np.int8), "weights"))
    nodes.append(helper.make_node("MatMulInteger", [source, "weights"], ["acc0"]))
    previous = "acc0"
    for step in range(rng.randint(1, 4)):
        zero = rng.random() < 0.5
        bias = [0] * m if zero else [rng.randint(-50, 50) for _ in range(m)]
        constants.append(numpy_helper.from_array(np.array(bias, dtype=np.int32), f"bias{step}"))
        nodes.append(helper.make_node("Add", [previous, f"bias{step}"], [f"acc{step + 1}"]))
        previous = f"acc{step + 1}"
    if rng.random() < 0.6:
        constants.append(numpy_helper.from_array(np.array([1] * m, dtype=np.int32), "dead_bias"))
        nodes.append(helper.make_node("Add", ["acc0", "dead_bias"], ["unused"]))
    nodes.append(helper.make_node("ArgMax", [previous], ["class"], axis=1, keepdims=0))
    outputs = [helper.make_tensor_value_info("class", TensorProto.INT64, [1])]
    if rng.random() < 0.5:
        outputs.insert(0, helper.make_tensor_value_info(previous, TensorProto.INT32, [1, m]))
    graph = helper.make_graph(nodes, f"pass_audit_{index}",
                              [helper.make_tensor_value_info("features", TensorProto.INT8, [1, feature_width])],
                              outputs, constants)
    model = helper.make_model(graph, ir_version=9, opset_imports=[helper.make_opsetid("", 13)])
    onnx.checker.check_model(model)
    return model


def evaluate_nodes(ir, nodes, vector):
    return importer.evaluate({**ir, "nodes": nodes}, vector)


def saturates(model, vector):
    """True when a QLinearMatMul result leaves INT8 range for this input.

    onnx 1.20.1 ReferenceEvaluator casts the rounded QLinearMatMul result with astype, which wraps
    instead of saturating as the ONNX operator specification requires, so such inputs are checked
    against the specification formula below instead of the reference evaluator.
    """
    constants = {item.name: numpy_helper.to_array(item) for item in model.graph.initializer}
    for node in model.graph.node:
        if node.op_type == "QLinearMatMul":
            scale = float(constants[node.input[1]] * constants[node.input[4]] / constants[node.input[6]])
            product = np.array([vector], dtype=np.int64) @ constants[node.input[3]].astype(np.int64)
            scaled = np.rint(product * scale)
            if (scaled < -128).any() or (scaled > 127).any():
                return True
    return False


def specification(model, vector):
    """ONNX operator-specification semantics (saturating QLinearMatMul) with numpy integers."""
    constants = {item.name: numpy_helper.to_array(item) for item in model.graph.initializer}
    values = {model.graph.input[0].name: np.array([vector], dtype=np.int64)}
    for node in model.graph.node:
        get = lambda name: values[name] if name in values else constants[name].astype(np.int64)
        if node.op_type == "QLinearMatMul":
            scale = float(constants[node.input[1]] * constants[node.input[4]] / constants[node.input[6]])
            result = np.clip(np.rint((get(node.input[0]) @ get(node.input[3])) * scale), -128, 127).astype(np.int64)
        elif node.op_type == "MatMulInteger":
            result = get(node.input[0]) @ get(node.input[1])
        elif node.op_type == "Add":
            result = get(node.input[0]) + get(node.input[1])
        else:
            result = np.argmax(get(node.input[0]), axis=1)
        values[node.output[0]] = result
    return {item.name: values[item.name].flatten().tolist() for item in model.graph.output}


def reference(model, ir, vectors):
    evaluator = ReferenceEvaluator(model)
    results, wrapped = [], 0
    for vector in vectors:
        if saturates(model, vector):
            wrapped += 1
            results.append(specification(model, vector))
            continue
        values = evaluator.run(None, {ir["input"]: np.array([vector], dtype=np.int8)})
        onnx_result = {name: data.flatten().tolist() for name, data in zip(ir["outputs"], values, strict=True)}
        if onnx_result != specification(model, vector):
            raise ValueError("specification formula disagrees with the ONNX reference on an in-range input")
        results.append(onnx_result)
    return results, wrapped


def all_values(ir, nodes, vector):
    return importer.evaluate({**ir, "nodes": nodes, "outputs": [node["output"] for node in nodes]}, vector)


def agrees(ir, nodes, vectors, expected):
    """Translation validation of a transformed schedule against the original IR and the oracle.

    Final outputs must equal the independent reference, and every surviving operation must read
    operands and produce a value identical to the operation it replaces in the original schedule.
    """
    original = {node["output"]: node for node in ir["nodes"]}
    try:
        lower_c.validate_schedule(ir, nodes)
        for vector, wanted in zip(vectors, expected, strict=True):
            if evaluate_nodes(ir, nodes, vector) != wanted:
                return False
            before = {**all_values(ir, ir["nodes"], vector), ir["input"]: vector}
            after = {**all_values(ir, nodes, vector), ir["input"]: vector}
            for node in nodes:
                source = original[node["output"]]
                if after[node["output"]] != before[node["output"]]:
                    return False
                for new, old in zip(node["inputs"], source["inputs"], strict=True):
                    if new != old and "constant" not in ir["tensors"][new] and after[new] != before[old]:
                        return False
        return True
    except (ValueError, KeyError, IndexError):
        return False


def canonical(ir):
    return json.dumps(ir, sort_keys=True, separators=(",", ":")).encode()


# Known-broken pass variants. Each must be rejected by the schedule check or the ONNX comparison.
def broken_scale_shift(ir):
    nodes = [{**node, "attributes": {**node["attributes"], "shift": node["attributes"]["shift"] + 1}}
             if node["op"] == "QLinearMatMul" else node for node in ir["nodes"]]
    return nodes


def broken_fold_any_bias(ir):
    aliases, nodes = {}, []
    for node in ir["nodes"]:
        inputs = [aliases.get(name, name) for name in node["inputs"]]
        if node["op"] == "Add" and node["output"] not in ir["outputs"]:
            aliases[node["output"]] = inputs[0]
        else:
            nodes.append({**node, "inputs": inputs})
    return nodes


def broken_fold_named_output(ir):
    aliases, nodes = {}, []
    for node in ir["nodes"]:
        inputs = [aliases.get(name, name) for name in node["inputs"]]
        if node["op"] == "Add" and not any(ir["tensors"][inputs[1]]["constant"]):
            aliases[node["output"]] = inputs[0]
        else:
            nodes.append({**node, "inputs": inputs})
    return nodes


def broken_dead_drop_live(ir):
    live, _ = workspace.live_schedule(ir)
    adds = [node for node in live if node["op"] == "Add"]
    return [node for node in live if node is not adds[-1]] if adds else live[1:]


def audit(model, name, rng, totals):
    path = ROOT / ".tooling" / "cc-pass-audit" / f"{name}.onnx"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(model.SerializeToString())
    ir = importer.import_model(path)
    width = ir["tensors"][ir["input"]]["shape"][1]
    vectors = [[127] * width, [-128] * width, [0] * width]
    vectors += [[rng.randint(-128, 127) for _ in range(width)] for _ in range(40)]
    vectors += [[rng.randint(-6, 6) for _ in range(width)] for _ in range(20)]
    expected, saturating = reference(model, ir, vectors)
    row = {"model": name, "onnx_sha256": sha(path.read_bytes()), "nodes": len(ir["nodes"]), "vectors": len(vectors),
           "onnx_reference_vectors": len(vectors) - saturating, "saturating_specification_vectors": saturating}
    totals["vectors"]["onnx_reference"] += len(vectors) - saturating
    totals["vectors"]["saturating_specification"] += saturating

    # Pass 1: requantization-scale folding happens during import; before = ONNX, after = IR shift.
    quantized = any(node["op"] == "QLinearMatMul" for node in ir["nodes"])
    if quantized:
        if not agrees(ir, ir["nodes"], vectors, expected):
            raise ValueError(f"{name}: scale folding changed results")
        caught = not agrees(ir, broken_scale_shift(ir), vectors, expected)
        totals["scale_folding"]["models"] += 1
        totals["scale_folding"]["mutants_caught"] += caught
        totals["scale_folding"]["mutants"] += 1
        row["scale_folding"] = {"checked": True, "mutant_caught": caught}

    # Pass 2: zero-bias folding.
    lower_c.validate_schedule(ir, ir["nodes"])
    folded = lower_c.fold_zero_bias(ir)
    if not agrees(folded, folded["nodes"], vectors, expected):
        raise ValueError(f"{name}: zero-bias folding changed results")
    removed = len(ir["nodes"]) - len(folded["nodes"])
    zero_adds = sum(1 for node in ir["nodes"] if node["op"] == "Add" and node["output"] not in ir["outputs"]
                    and not any(ir["tensors"][node["inputs"][1]]["constant"]))
    row["zero_bias"] = {"removed": removed}
    totals["zero_bias"]["models"] += 1
    totals["zero_bias"]["removed"] += removed
    live_nodes, _ = workspace.live_schedule(ir)
    live_nonzero = any(node["op"] == "Add" and node["output"] not in ir["outputs"]
                       and any(ir["tensors"][node["inputs"][1]]["constant"]) for node in live_nodes)
    named_zero = any(node["op"] == "Add" and node["output"] in ir["outputs"]
                     and not any(ir["tensors"][node["inputs"][1]]["constant"]) for node in ir["nodes"])
    # A mutant counts only where it changes a live value; folding a dead Add is equivalent.
    for mutant, applicable, broken in (("fold_nonzero_bias", live_nonzero, broken_fold_any_bias(ir)),
                                       ("fold_named_output", named_zero, broken_fold_named_output(ir))):
        if applicable:
            caught = not agrees(ir, broken, vectors, expected)
            totals["zero_bias"]["mutants"] += 1
            totals["zero_bias"]["mutants_caught"] += caught
            row["zero_bias"][mutant] = caught
    if lower_c.lower(ir, fold_zeros=False)[1]["zero_bias_nodes_removed"] != 0:
        raise ValueError(f"{name}: disabled zero-bias folding removed nodes")
    if lower_c.lower(ir, fold_zeros=True)[1]["zero_bias_nodes_removed"] != removed or removed > zero_adds:
        raise ValueError(f"{name}: zero-bias manifest count differs")

    # Pass 3: dead-node elimination.
    live, _ = workspace.live_schedule(ir)
    if not agrees(ir, live, vectors, expected):
        raise ValueError(f"{name}: dead-node elimination changed results")
    kept, _, _ = workspace.allocate(ir, "reuse", eliminate_dead=False)
    if kept != ir["nodes"]:
        raise ValueError(f"{name}: disabled dead-node elimination changed the schedule")
    dead = len(ir["nodes"]) - len(live)
    caught = not agrees(ir, broken_dead_drop_live(ir), vectors, expected)
    totals["dead_node"]["models"] += 1
    totals["dead_node"]["removed"] += dead
    totals["dead_node"]["mutants"] += 1
    totals["dead_node"]["mutants_caught"] += caught
    row["dead_node"] = {"removed": dead, "mutant_caught": caught}

    # Deterministic serialization of each stage, compared across a fresh process.
    stages = {"import": ir, "zero_bias": folded, "dead_node": {**ir, "nodes": live}}
    row["ir_sha256"] = {stage: hashlib.sha256(canonical(value)).hexdigest() for stage, value in stages.items()}
    return path, row


FRESH = """
import hashlib, json, sys
sys.path.insert(0, sys.argv[2]); sys.path.insert(0, sys.argv[3])
from importer import import_model
from lower_c import fold_zero_bias
from workspace import live_schedule
from pathlib import Path
ir = import_model(Path(sys.argv[1]))
canon = lambda v: hashlib.sha256(json.dumps(v, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
print(json.dumps({"import": canon(ir), "zero_bias": canon(fold_zero_bias(ir)), "dead_node": canon({**ir, "nodes": live_schedule(ir)[0]})}))
"""


def main():
    run_id = datetime.now(timezone.utc).strftime("k3-cc-pass-audit-%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    folder = ROOT / "evidence" / run_id
    folder.mkdir()
    rng = random.Random(20261210)
    totals = {key: {"models": 0, "mutants": 0, "mutants_caught": 0, "removed": 0}
              for key in ("scale_folding", "zero_bias", "dead_node")}
    totals["vectors"] = {"onnx_reference": 0, "saturating_specification": 0}
    rows, paths = [], []
    models = [(random_graph(rng, i), f"generated_{i:02d}") for i in range(24)]
    source, names = ARCHIVED
    for filename in names:
        models.append((onnx.load(ROOT / "evidence" / source / filename), filename.removesuffix(".onnx")))
    for model, name in models:
        path, row = audit(model, name, rng, totals)
        fresh = subprocess.run([sys.executable, "-B", "-c", FRESH, str(path), str(ROOT / "packages/fault-cc"),
                                str(ROOT / "packages/fault-cc")], capture_output=True, text=True, check=True)
        row["fresh_process_identical"] = json.loads(fresh.stdout) == row["ir_sha256"]
        if not row["fresh_process_identical"]:
            raise ValueError(f"{name}: IR serialization differs across processes")
        rows.append(row)
        paths.append(path)
    vector_totals = totals.pop("vectors")
    for key, total in totals.items():
        if total["mutants"] == 0 or total["mutants_caught"] != total["mutants"]:
            raise ValueError(f"{key}: a broken pass variant was not caught")
    if totals["zero_bias"]["removed"] == 0 or totals["dead_node"]["removed"] == 0:
        raise ValueError("fixtures did not exercise both removal passes")
    (folder / "models.json").write_text(json.dumps(rows, indent=2) + "\n", encoding="utf-8", newline="\n")
    for path in paths:
        (folder / path.name).write_bytes(path.read_bytes())
    receipt = {"run_id": run_id, "exit": 0, "models": len(rows), "oracle": "onnx.reference.ReferenceEvaluator",
               "passes": totals, "vectors": vector_totals,
               "oracle_note": ("onnx 1.20.1 ReferenceEvaluator wraps QLinearMatMul results outside INT8 instead of "
                               "saturating as the operator specification requires; those inputs use a numpy "
                               "specification formula, which is cross-checked against the evaluator on every in-range input."),
               "scope": ("Host-level per-pass audit on 24 generated graphs and both archived heads. Firmware and RTL "
                         "agreement for the same passes is recorded in earlier k3-cc-v1 receipts."),
               "software_sha256": {p: sha((ROOT / p).read_bytes()) for p in (
                   "packages/fault-cc/importer.py", "packages/fault-cc/lower_c.py", "packages/fault-cc/workspace.py",
                   "tests/run_cc_pass_audit.py")},
               "files_sha256": {item.name: sha(item.read_bytes()) for item in sorted(folder.iterdir())}}
    (folder / "receipt.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps({"run_id": run_id, "passes": totals, "vectors": vector_totals}))


if __name__ == "__main__":
    main()
