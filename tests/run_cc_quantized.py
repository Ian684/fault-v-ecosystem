"""Validate the bounded QLinearMatMul path against ONNX and directed arithmetic."""
from datetime import datetime, timezone
import json
from pathlib import Path
import random
from tempfile import TemporaryDirectory
from uuid import uuid4

import numpy as np
from onnx import TensorProto, helper, numpy_helper
from onnx.reference import ReferenceEvaluator

from run_rtl import ROOT, sha
from run_sdk_smoke import module_at


def graph(first, second, scale=0.5, zero=0):
    inputs, width = first.shape
    classes = second.shape[1]
    constants = [
        numpy_helper.from_array(first, "pre"),
        numpy_helper.from_array(second, "head"),
        numpy_helper.from_array(np.array(scale, dtype=np.float32), "scale"),
        numpy_helper.from_array(np.array(1.0, dtype=np.float32), "one"),
        numpy_helper.from_array(np.array(zero, dtype=np.int8), "zero"),
    ]
    nodes = [
        helper.make_node("QLinearMatMul", ["features", "scale", "zero", "pre", "one", "zero", "one", "zero"],
                         ["activation"]),
        helper.make_node("MatMulInteger", ["activation", "head"], ["logits"]),
        helper.make_node("ArgMax", ["logits"], ["class"], axis=1, keepdims=0),
    ]
    proto = helper.make_graph(
        nodes, "quantized_head", [helper.make_tensor_value_info("features", TensorProto.INT8, [1, inputs])],
        [helper.make_tensor_value_info("activation", TensorProto.INT8, [1, width]),
         helper.make_tensor_value_info("logits", TensorProto.INT32, [1, classes]),
         helper.make_tensor_value_info("class", TensorProto.INT64, [1])], constants,
    )
    return helper.make_model(proto, ir_version=9, opset_imports=[helper.make_opsetid("", 13)])


def main():
    compiler = module_at("faultcc_quant", ROOT / "packages/fault-cc/importer.py")
    weights = np.diag([1, 1, -1, -1]).astype(np.int8)
    head = np.array([[2, -1, 4], [1, 1, 0], [-3, 2, 1], [1, 0, 1]], dtype=np.int8)
    model = graph(weights, head)
    run_id = datetime.now(timezone.utc).strftime("k3-cc-quant-%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    folder = ROOT / "evidence" / run_id
    folder.mkdir()
    path = folder / "quantized_head.onnx"
    path.write_bytes(model.SerializeToString())
    ir = compiler.import_model(path)
    ref = ReferenceEvaluator(model)
    rng = random.Random(419)
    cases = [[1, 3, 1, 3], [-1, -3, -1, -3], [127, -128, 127, -128]]
    cases.extend(rng.choices(range(-128, 128), k=4) for _ in range(128))
    for features in cases:
        reference = ref.run(None, {"features": np.array([features], dtype=np.int8)})
        predicted = compiler.evaluate(ir, features)
        if any(predicted[name] != data.flatten().tolist() for name, data in zip(ir["outputs"], reference, strict=True)):
            raise ValueError("quantized IR disagrees with ONNX on an in-range result")
    with TemporaryDirectory() as temp:
        probe = Path(temp) / "probe.onnx"
        for invalid in (graph(weights, head, 0.3), graph(weights, head, zero=1), graph(weights, head, 2.0)):
            probe.write_bytes(invalid.SerializeToString())
            try:
                compiler.import_model(probe)
            except ValueError:
                pass
            else:
                raise ValueError("invalid quantization unexpectedly accepted")
    amplified = np.diag([127, 127, 127, 127]).astype(np.int8)
    saturation_model = folder / "saturating_head.onnx"
    saturation_model.write_bytes(graph(amplified, head).SerializeToString())
    vector = {"input": [127, -128, 1, -1], "output": [127, -128, 64, -64, -130, -127, 508, 2]}
    actual = compiler.evaluate(compiler.import_model(saturation_model), vector["input"])
    if actual["activation"] + actual["logits"] + actual["class"] != vector["output"]:
        raise ValueError("signed saturation or ties-to-even is incorrect")
    vector_path = folder / "saturation.json"
    vector_path.write_text(json.dumps([vector], indent=2) + "\n", encoding="utf-8", newline="\n")
    receipt = {"run_id": run_id, "exit": 0, "onnx_reference_vectors": len(cases),
               "scope": "Operator fixtures only. Saturation checked against ONNX specification values.",
               "saturation_directed_vectors": 1, "rejected_quantizations": 3,
               "files_sha256": {item.name: sha(item.read_bytes()) for item in (path, saturation_model, vector_path)}}
    (folder / "receipt.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps(receipt))


if __name__ == "__main__":
    main()
