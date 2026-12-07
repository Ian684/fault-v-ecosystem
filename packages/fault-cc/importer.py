"""Import a bounded ONNX opset 13 integer classifier graph as typed FaultCC IR."""
import hashlib
from math import frexp, isfinite, prod


INPUT_LIMIT = 1 << 20
NODE_LIMIT = 128
ELEMENT_LIMIT = 16384


def checked_initializer(item, allowed_types, max_rank, max_elements=ELEMENT_LIMIT):
    """Validate storage bounds before numpy materializes an ONNX tensor."""
    from onnx import TensorProto, numpy_helper

    if item.external_data or item.data_location != TensorProto.DEFAULT:
        raise ValueError("external tensor data is forbidden")
    if item.data_type not in allowed_types:
        raise ValueError("unsupported initializer type")
    if len(item.dims) > max_rank or any(dim <= 0 for dim in item.dims) or prod(item.dims) > max_elements:
        raise ValueError("unsupported or oversized initializer shape")
    try:
        return numpy_helper.to_array(item)
    except (TypeError, ValueError, OverflowError) as error:
        raise ValueError(f"invalid initializer payload: {item.name}") from error


def quantized_shift(scales, zeros):
    exponents = []
    for tensor in scales:
        if tensor["dtype"] != "f32" or tensor["shape"] or "constant" not in tensor:
            raise ValueError("QLinearMatMul requires constant scalar FLOAT scales")
        mantissa, exponent = frexp(tensor["constant"][0])
        if mantissa != 0.5 or not -24 <= exponent - 1 <= 24:
            raise ValueError("QLinearMatMul scales must be powers of two in the supported range")
        exponents.append(exponent - 1)
    if any(t["dtype"] != "i8" or t["shape"] or t.get("constant") != [0] for t in zeros):
        raise ValueError("QLinearMatMul requires constant scalar INT8 zero points of zero")
    shift = exponents[2] - exponents[0] - exponents[1]
    if not 0 <= shift <= 24:
        raise ValueError("QLinearMatMul requantization shift outside 0..24")
    return shift


def import_model(path):
    import onnx
    from google.protobuf.message import DecodeError
    from onnx import TensorProto

    with path.open("rb") as stream:
        raw = stream.read(INPUT_LIMIT + 1)
    if not 0 < len(raw) <= INPUT_LIMIT:
        raise ValueError("ONNX input size outside compiler limits")
    try:
        model = onnx.load_model_from_string(raw)
    except DecodeError as error:
        raise ValueError("invalid ONNX protobuf encoding") from error
    if [(item.domain, item.version) for item in model.opset_import] != [("", 13)]:
        raise ValueError("FaultCC requires ONNX default-domain opset 13")
    graph = model.graph
    if (model.functions or model.training_info or graph.sparse_initializer or
            not 0 < len(graph.node) <= NODE_LIMIT or len(graph.input) != 1 or not graph.output
            or len(graph.initializer) > NODE_LIMIT or len(graph.output) > NODE_LIMIT):
        raise ValueError("unsupported ONNX graph structure")
    formats = {TensorProto.INT8: "i8", TensorProto.INT32: "i32", TensorProto.INT64: "i64",
               TensorProto.FLOAT: "f32"}

    def legal_shape(dims):
        if not 1 <= len(dims) <= 2 or any(d <= 0 for d in dims) or prod(dims) > ELEMENT_LIMIT:
            raise ValueError("unsupported or oversized tensor shape")
        return list(dims)

    def value_type(value):
        tensor = value.type.tensor_type
        if not tensor.HasField("shape") or tensor.elem_type not in formats:
            raise ValueError(f"unsupported tensor type: {value.name}")
        dims = tensor.shape.dim
        if any(not item.HasField("dim_value") for item in dims):
            raise ValueError(f"dynamic or unspecified dimension: {value.name}")
        return formats[tensor.elem_type], legal_shape([item.dim_value for item in dims])

    for node in graph.node:
        if node.domain or node.op_type not in {"MatMulInteger", "QLinearMatMul", "Add", "ArgMax"}:
            raise ValueError(f"unsupported ONNX operator: {node.domain}:{node.op_type}")
        if any(a.type != onnx.AttributeProto.INT for a in node.attribute):
            raise ValueError("only integer operator attributes are supported")
    for item in graph.initializer:
        if item.external_data or item.data_location != TensorProto.DEFAULT:
            raise ValueError("external tensor data is forbidden")
        if item.data_type not in {TensorProto.INT8, TensorProto.INT32, TensorProto.FLOAT}:
            raise ValueError("unsupported initializer type")
        if item.dims:
            legal_shape(item.dims)
    try:
        onnx.checker.check_model(model)
    except onnx.checker.ValidationError as error:
        raise ValueError(f"invalid ONNX graph: {error}") from error

    tensors, bounds, nodes = {}, {}, []
    source = graph.input[0]
    dtype, shape = value_type(source)
    if dtype != "i8" or len(shape) != 2 or shape[0] != 1:
        raise ValueError("input must be a signed INT8 [1, features] tensor")
    tensors[source.name] = {"dtype": dtype, "shape": shape}
    for item in graph.initializer:
        if item.name in tensors:
            raise ValueError(f"initializer redefines {item.name}")
        values = checked_initializer(item, {TensorProto.INT8, TensorProto.INT32, TensorProto.FLOAT}, 2).reshape(-1).tolist()
        if item.data_type == TensorProto.FLOAT and not all(map(isfinite, values)):
            raise ValueError("nonfinite FLOAT initializer")
        tensors[item.name] = {"dtype": formats[item.data_type], "shape": list(item.dims), "constant": values}

    for node in graph.node:
        operator, inputs = node.op_type, list(node.input)
        expected_arity = {"ArgMax": 1, "QLinearMatMul": 8}.get(operator, 2)
        if len(inputs) != expected_arity or any(value not in tensors for value in inputs):
            raise ValueError(f"unsupported input wiring: {operator}")
        if len(node.output) != 1 or node.output[0] in tensors:
            raise ValueError(f"unsupported output wiring: {operator}")
        out = node.output[0]
        attrs = {item.name: item.i for item in node.attribute}
        operands = [tensors[key] for key in inputs]
        if operator in {"MatMulInteger", "QLinearMatMul"}:
            x = operands[0]
            w = operands[1 if operator == "MatMulInteger" else 3]
            if (attrs or x["dtype"] != "i8" or "constant" in x or len(x["shape"]) != 2
                    or w["dtype"] != "i8" or "constant" not in w
                    or len(w["shape"]) != 2 or x["shape"][1] != w["shape"][0]):
                raise ValueError(f"{operator} requires signed matrix input and constant compatible weights")
            width = w["shape"][1]
            if operator == "QLinearMatMul":
                attrs["shift"] = quantized_shift([operands[i] for i in (1, 4, 6)],
                                                  [operands[i] for i in (2, 5, 7)])
                inputs = [inputs[0], inputs[3]]
                target = {"dtype": "i8", "shape": [1, width]}
            else:
                max_abs = [128 * sum(abs(v) for v in w["constant"][i::width]) for i in range(width)]
                bounds[out] = [(-bound, bound) for bound in max_abs]
                target = {"dtype": "i32", "shape": [1, width]}
        elif operator == "Add":
            if inputs[1] in bounds:
                inputs.reverse()
                operands.reverse()
            x, bias = operands
            width = x["shape"][-1]
            if (attrs or inputs[0] not in bounds or bias["dtype"] != "i32"
                    or "constant" not in bias or bias["shape"] not in ([width], [1, width])):
                raise ValueError("Add requires INT32 activations and a constant broadcast bias")
            limits = [(lo + b, hi + b) for (lo, hi), b in zip(bounds[inputs[0]], bias["constant"])]
            if any(lo < -2**31 or hi >= 2**31 for lo, hi in limits):
                raise ValueError("Add can overflow the INT32 accumulator")
            bounds[out] = limits
            target = {"dtype": "i32", "shape": x["shape"]}
        else:
            if (set(attrs) - {"axis", "keepdims", "select_last_index"} or inputs[0] == source.name
                    or "constant" in operands[0] or operands[0]["dtype"] not in {"i8", "i32"}
                    or attrs.get("axis", 0) not in (1, -1) or attrs.get("keepdims", 1) not in (0, 1)
                    or attrs.get("select_last_index", 0) != 0):
                raise ValueError("ArgMax requires the feature axis and first-index ties")
            target = {"dtype": "i64", "shape": [1, 1] if attrs.get("keepdims", 1) else [1]}
        tensors[out] = target
        nodes.append({"op": operator, "inputs": inputs, "output": out, "attributes": attrs})

    outputs = []
    for value in graph.output:
        if value.name in outputs or value.name not in tensors:
            raise ValueError("missing or duplicate graph output")
        dtype, dims = value_type(value)
        if {"dtype": dtype, "shape": dims} != tensors[value.name]:
            raise ValueError(f"declared output differs from inferred type: {value.name}")
        outputs.append(value.name)
    return {"format": "faultcc-ir/1", "opset": 13, "source_sha256": hashlib.sha256(raw).hexdigest(),
            "input": source.name, "outputs": outputs, "tensors": tensors, "nodes": nodes}


def evaluate(ir, feature_vector):
    """Execute the importer IR with exact host integer semantics for validation."""
    if (len(feature_vector) != ir["tensors"][ir["input"]]["shape"][1]
            or any(type(value) is not int or not -128 <= value <= 127 for value in feature_vector)):
        raise ValueError("invalid INT8 feature vector")
    values = {name: item["constant"] for name, item in ir["tensors"].items() if "constant" in item}
    values[ir["input"]] = feature_vector
    for node in ir["nodes"]:
        op, operands, target = node["op"], node["inputs"], node["output"]
        left = values[operands[0]]
        if op in {"MatMulInteger", "QLinearMatMul"}:
            right = values[operands[1]]
            width = ir["tensors"][target]["shape"][1]
            result = [sum(a * b for a, b in zip(left, right[i::width], strict=True)) for i in range(width)]
            if op == "QLinearMatMul":
                divisor = 1 << node["attributes"]["shift"]
                result = [max(-128, min(127, round(value / divisor))) for value in result]
        elif op == "Add":
            result = [a + b for a, b in zip(left, values[operands[1]], strict=True)]
        elif op == "ArgMax":
            result = [left.index(max(left))]
        else:
            raise ValueError(f"unsupported imported operator: {op}")
        values[target] = result
    return {name: values[name] for name in ir["outputs"]}
