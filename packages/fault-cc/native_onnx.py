"""Canonical ONNX representation of the exact native causal INT8 networks."""
from hashlib import sha256
import json

from native import check_target_memory, lower, parse  # noqa: F401 (fv.py takes the first two from here)
from importer import checked_initializer

OPSET = 13


def export_model(ir):
    import numpy as np
    from onnx import TensorProto as T, helper, numpy_helper

    nodes, tensors = [], []

    def constant(name, value, dtype):
        tensors.append(numpy_helper.from_array(np.asarray(value, dtype=dtype), name))
        return name

    def node(op, name, *inputs, **attributes):
        nodes.append(helper.make_node(op, inputs, [name], name=name, **attributes))
        return name

    zero = constant("zero", 0, np.int64)
    cap = constant("relu_cap", 127, np.int64)

    def requant(name, value, layer):
        wide = node("Cast", name + "_wide", value, to=T.INT64)
        product = node("Mul", name + "_product", wide, constant(name + "_m", layer["multiplier"], np.int64))
        # ReLU absorbs every negative value, so round the positive magnitude directly.
        positive = node("Max", name + "_positive", product, zero)
        rounded = node("Add", name + "_round", positive, constant(name + "_half", 1 << (layer["shift"] - 1), np.int64))
        scaled = node("Div", name + "_scaled", rounded, constant(name + "_divisor", 1 << layer["shift"], np.int64))
        bounded = node("Min", name + "_limited", scaled, cap)
        return node("Cast", name + "_relu8", bounded, to=T.INT8)

    value = "samples"
    for index, layer in enumerate(ir["convs"]):
        name = f"conv{index}"
        dims = (layer["channels"], layer["taps"], layer["input_channels"])
        weights = np.asarray(layer["weights"], dtype=np.int8).reshape(dims)[:, ::-1, :].transpose(0, 2, 1)
        bias = np.asarray(layer["bias"], dtype=np.int32).reshape(1, -1, 1)
        attributes = dict(pads=[layer["taps"] - layer["stride"], 0], strides=[layer["stride"]])
        op = layer.get("depthwise_op", "ConvInteger")
        if "depthwise_op" in layer:
            lanes = np.arange(layer["channels"])
            attributes["group"] = len(lanes)
            weights = weights[lanes, lanes, :][:, None, :]
        kernel = constant(name + "_weights", weights, np.int8)
        if op == "Conv":
            # Each sum has at most 64 signed byte products, exact in binary32.
            x = node("Cast", name + "_x32", value, to=T.FLOAT)
            w = node("Cast", name + "_w32", kernel, to=T.FLOAT)
            dot = node(op, name, x, w, **attributes)
            conv = node("Cast", name + "_i32", dot, to=T.INT32)
        else:
            conv = node(op, name, value, kernel, **attributes)
        value = requant(name, node("Add", name + "_sum", conv, constant(name + "_bias", bias, np.int32)), layer)

    if ir["head"] == "gap":
        value = node("Cast", "frames_i32", value, to=T.INT32)
        features = node("ReduceSum", "features", value, constant("time_axis", [2], np.int64), keepdims=0)
    else:
        value = node("Transpose", "frames_nfc", value, perm=[0, 2, 1])
        features = node("Flatten", "features", value, axis=1)

    def dense(name, value, layer, wide=False, output=None):
        weights = constant(name + "_weights", np.asarray(layer["weights"]).T, np.int8)
        if wide:
            weights = node("Cast", name + "_weights_i32", weights, to=T.INT32)
        dot = node("MatMul" if wide else "MatMulInteger", name + "_dot", value, weights)
        return node("Add", output or name + "_sum", dot, constant(name + "_bias", layer["bias"], np.int32))

    hidden = requant("fc1", dense("fc1", features, ir["fc1"], wide=ir["head"] == "gap"), ir["fc1"])
    logits = dense("fc2", hidden, ir["fc2"], output="logits")
    node("ArgMax", "class", logits, axis=1, keepdims=0, select_last_index=0)
    graph = helper.make_graph(nodes, "faultcc_causal_conv1d", [helper.make_tensor_value_info(
        "samples", T.INT8, [1, 1, ir["input_window"]])], [helper.make_tensor_value_info(
            "logits", T.INT32, [1, len(ir["classes"])]), helper.make_tensor_value_info("class", T.INT64, [1])], tensors)
    model = helper.make_model(graph, opset_imports=[helper.make_opsetid("", OPSET)], ir_version=8,
                              producer_name="FaultCC")
    labels = model.metadata_props.add()
    labels.key = "faultv.classes"
    labels.value = json.dumps(ir["classes"], ensure_ascii=True, separators=(",", ":"))
    return model


def convolution_weights(node, weights, channels):
    """Embed multiplier-one depthwise filters in the existing dense v1 ABI."""
    import numpy as np
    from onnx import AttributeProto

    attrs = {a.name: a for a in node.attribute}
    extra = attrs.keys() - {"group", "pads", "strides"}
    if extra or len(attrs) != len(node.attribute):
        raise ValueError(f"{node.name}: unsupported convolution attributes {sorted(extra)} or duplicates")
    if weights.ndim != 3 or node.op_type not in ("ConvInteger", "Conv"):
        raise ValueError(f"{node.name}: expected 1-D ConvInteger or depthwise Conv")
    cout, cin, taps = weights.shape
    stride = attrs.get("strides")
    if (stride is None or stride.type != AttributeProto.INTS or len(stride.ints) != 1
            or not 1 <= stride.ints[0] <= taps or "pads" not in attrs
            or list(attrs["pads"].ints) != [taps - stride.ints[0], 0]):
        raise ValueError(f"{node.name}: require one stride and causal pads [taps - stride, 0]")
    if "group" not in attrs:
        if node.op_type == "Conv":
            raise ValueError(f"{node.name}: Conv requires depthwise group")
        return weights, stride.ints[0], None
    group = attrs["group"]
    if (group.type != AttributeProto.INT or group.i != channels or cout != channels
            or cin != 1 or channels > 64 or taps > 64):
        raise ValueError(f"{node.name}: depthwise requires group = input = output channels and [C,1,K], C,K <= 64")
    dense = np.zeros((channels, channels, taps), dtype=weights.dtype)
    lanes = np.arange(channels)
    dense[lanes, lanes] = weights[:, 0]
    return dense, stride.ints[0], node.op_type


def import_model(path):
    import onnx
    from google.protobuf.message import DecodeError
    from onnx import TensorProto

    with path.open("rb") as stream:
        raw = stream.read((1 << 20) + 1)
    if not 0 < len(raw) <= 1 << 20:
        raise ValueError("native ONNX size outside compiler limits")
    try:
        model = onnx.load_model_from_string(raw)
        graph = model.graph
        if (model.functions or model.training_info or graph.sparse_initializer or not 0 < len(graph.node) <= 128
                or len(graph.input) != 1 or len(graph.output) != 2 or len(graph.initializer) > 64
                or [(x.domain, x.version) for x in model.opset_import] != [("", OPSET)]):
            raise ValueError("unsupported native ONNX container")
        nodes = {node.name: node for node in graph.node}
        if len(nodes) != len(graph.node) or len({item.name for item in graph.initializer}) != len(graph.initializer):
            raise ValueError("duplicate native ONNX node or initializer")
        input_type = graph.input[0].type.tensor_type
        shape = input_type.shape.dim
        if (input_type.elem_type != TensorProto.INT8 or len(shape) != 3
                or any(not dim.HasField("dim_value") for dim in shape)
                or [dim.dim_value for dim in shape[:2]] != [1, 1]
                or not 1 <= shape[2].dim_value <= 16384):
            raise ValueError("native ONNX input requires a fixed INT8 [1, 1, window] shape")
        tensors = {item.name: checked_initializer(item, {TensorProto.INT8, TensorProto.INT32, TensorProto.INT64},
                                                   3, max_elements=1 << 20)
                   for item in graph.initializer}
        labels = json.loads(next(item.value for item in model.metadata_props if item.key == "faultv.classes"))
        head = "gap" if nodes["fc1_dot"].op_type == "MatMul" else "flat"

        def quantization(name):
            multiplier = int(tensors[name + "_m"].item())
            divisor = int(tensors[name + "_divisor"].item())
            if divisor < 2 or divisor & (divisor - 1):
                raise ValueError("native ONNX divisor must be a power of two")
            return {"M": multiplier, "shift": divisor.bit_length() - 1}

        layers = []
        depthwise = {}
        for index in range(3):
            name = f"conv{index}"
            weights, stride, op = convolution_weights(nodes[name], tensors[name + "_weights"],
                                                       layers[-1]["cout"] if layers else 1)
            if op:
                depthwise[index] = op
            cout, cin, taps = weights.shape
            layers.append({"cin": cin, "cout": cout, "k": taps, "s": stride, "weight": weights[:, :, ::-1].tolist(),
                           "bias": tensors[name + "_bias"].flatten().tolist(), **quantization(name)})

        def dense(name):
            weights = tensors[name + "_weights"]
            return {"weight": weights.T.tolist(), "bias": tensors[name + "_bias"].tolist(), "fan_in": weights.shape[0]}

        fc1, fc2 = dense("fc1"), dense("fc2")
        ir = parse({"format": "faultv2-int8-causal-conv1d-v0", "classes": labels, "convs": layers,
                    "arch": {"head": head, "window": shape[2].dim_value, "hidden": len(fc1["bias"]),
                             "classes": len(labels), "convs": layers},
                    "fc1": {**fc1, **quantization("fc1"), "input": "frame_sum" if head == "gap" else "frames"},
                    "fc2": fc2}, sha256(raw).hexdigest())
        for index, op in depthwise.items():
            ir["convs"][index]["depthwise_op"] = op
        if model != export_model(ir):
            raise ValueError("native ONNX graph or constants are outside the canonical exact form")
        return ir
    except (DecodeError, IndexError, KeyError, OverflowError, StopIteration, TypeError) as exc:
        raise ValueError("malformed native ONNX graph") from exc
