"""Lower the validated integer graph to a freestanding FaultNN C entry point."""
from math import prod

from workspace import allocate


def validate_schedule(ir, nodes):
    tensors = ir["tensors"]
    ready = {name for name, tensor in tensors.items() if "constant" in tensor}
    ready.add(ir["input"])
    for node in nodes:
        inputs, output, op = node["inputs"], node["output"], node["op"]
        if not set(inputs) <= ready or output in ready or output not in tensors:
            raise ValueError("invalid typed IR dependency")
        left = tensors[inputs[0]]
        target = tensors[output]
        if op in {"MatMulInteger", "QLinearMatMul"}:
            right = tensors[inputs[1]]
            expected_dtype = "i8" if op == "QLinearMatMul" else "i32"
            if (left["dtype"] != "i8" or right["dtype"] != "i8" or "constant" not in right
                    or len(left["shape"]) != 2 or len(right["shape"]) != 2
                    or left["shape"][1] != right["shape"][0]
                    or target != {"dtype": expected_dtype, "shape": [1, right["shape"][1]]}):
                raise ValueError("invalid typed IR matrix shape or type")
            if op == "QLinearMatMul" and not 0 <= node["attributes"].get("shift", -1) <= 24:
                raise ValueError("invalid typed IR requantization shift")
        elif op == "Add":
            bias = tensors[inputs[1]]
            if (left["dtype"] != "i32" or target != left or bias["dtype"] != "i32" or "constant" not in bias
                    or bias["shape"] not in (left["shape"], left["shape"][1:])):
                raise ValueError("invalid typed IR bias shape or type")
        elif op == "ArgMax":
            shape = [1, 1] if node["attributes"].get("keepdims", 1) else [1]
            if left["dtype"] not in {"i8", "i32"} or target != {"dtype": "i64", "shape": shape}:
                raise ValueError("invalid typed IR argmax shape or type")
        else:
            raise ValueError("unsupported typed IR operation")
        ready.add(output)
    if not set(ir["outputs"]) <= ready:
        raise ValueError("typed IR schedule has an undefined output")


def fold_zero_bias(ir):
    aliases = {}
    nodes = []
    for node in ir["nodes"]:
        inputs = [aliases.get(name, name) for name in node["inputs"]]
        output = node["output"]
        if node["op"] == "Add" and output not in ir["outputs"] and not any(ir["tensors"][inputs[1]]["constant"]):
            aliases[output] = inputs[0]
        else:
            nodes.append({**node, "inputs": inputs})
    return {**ir, "nodes": nodes}


def lower(ir, storage="reuse", *, eliminate_dead=True, fold_zeros=False):
    validate_schedule(ir, ir["nodes"])
    original_node_count = len(ir["nodes"])
    if fold_zeros:
        ir = fold_zero_bias(ir)
        validate_schedule(ir, ir["nodes"])
    tensors = ir["tensors"]
    names = {name: f"tensor_{i}" for i, name in enumerate(tensors)}
    names[ir["input"]] = "features"
    live, used, plan = allocate(ir, storage, eliminate_dead=eliminate_dead)
    validate_schedule(ir, live)
    work = plan["peak_bytes"]
    if work > 512:
        raise ValueError("intermediate workspace exceeds the v1 C lowering stack budget")
    output_count = sum(prod(tensors[name]["shape"]) for name in ir["outputs"])
    products = {"MatMulInteger", "QLinearMatMul"}
    weights = {node["inputs"][1] for node in live if node["op"] in products}
    operands = {name for node in live for name in node["inputs"]}
    constants = [name for name, info in tensors.items() if name in used and name in operands and "constant" in info]
    lines = ['#include "fault_nn.h"', ""]
    if any(node["op"] == "QLinearMatMul" for node in live):
        lines.extend((
            "static int32_t requantize_even(int32_t value, unsigned shift)",
            "{",
            "    uint32_t magnitude = value < 0 ? 0u - (uint32_t)value : (uint32_t)value;",
            "    uint32_t rounded = magnitude >> shift;",
            "    if (shift) {",
            "        uint32_t half = 1u << (shift - 1);",
            "        uint32_t remainder = magnitude & ((half << 1) - 1);",
            "        rounded += remainder > half || (remainder == half && (rounded & 1u));",
            "    }",
            "    int32_t result = value < 0 ? -(int32_t)rounded : (int32_t)rounded;",
            "    return result < -128 ? -128 : (result > 127 ? 127 : result);",
            "}", "",
        ))
    for name in constants:
        info = tensors[name]
        value = info["constant"]
        if name in weights:
            cols = info["shape"][1]
            value = [x for col in range(cols) for x in value[col::cols]]
        dtype = {"i8": "int8_t", "i32": "int32_t"}[info["dtype"]]
        lines.append(f"static const {dtype} {names[name]}[] = {{{', '.join(map(str, value))}}};")
    lines.extend(("", "fv_nn_status fv_model_run(const int8_t *features, int64_t *output, size_t capacity)",
                  "{", f"    if (!features || !output || capacity != {output_count})",
                  "        return FV_NN_INVALID;"))
    if work:
        lines.append(f"    int32_t workspace[{work // 4}];")
    for node in live:
        out = names[node["output"]]
        left = names[node["inputs"][0]]
        count = prod(tensors[node["output"]]["shape"])
        offset = plan["tensors"][node["output"]]["offset"]
        lines.append(f"    int32_t *const {out} = workspace + {offset // 4};")
        op = node["op"]
        if op in products:
            right = names[node["inputs"][1]]
            width = tensors[node["inputs"][0]]["shape"][1]
            lines.append(f"    for (size_t i = 0; i < {count}; ++i) {{")
            if node["inputs"][0] == ir["input"]:
                lines.extend((f"        if (fv_nn_dot((fv_nn_i8){{{left}, {width}}},",
                              f"                      (fv_nn_i8){{{right} + i * {width}, {width}}}, 0, &{out}[i]))",
                              "            return FV_NN_INVALID;"))
            else:
                lines.extend(("        int32_t sum = 0;", f"        for (size_t j = 0; j < {width}; ++j)",
                              f"            sum += {left}[j] * {right}[i * {width} + j];",
                              f"        {out}[i] = sum;"))
            if op == "QLinearMatMul":
                lines.append(f"        {out}[i] = requantize_even({out}[i], {node['attributes']['shift']});")
            lines.append("    }")
        elif op == "Add":
            right = names[node["inputs"][1]]
            lines.extend((f"    for (size_t i = 0; i < {count}; ++i)",
                          f"        {out}[i] = {left}[i] + {right}[i];"))
        else:
            width = tensors[node["inputs"][0]]["shape"][1]
            lines.extend((f"    size_t {out}_index;", f"    if (fv_nn_argmax_i32((fv_nn_i32){{{left}, {width}}}, &{out}_index))",
                          "        return FV_NN_INVALID;", f"    {out}[0] = (int32_t){out}_index;"))
    offset = 0
    for name in ir["outputs"]:
        size = prod(tensors[name]["shape"])
        lines.extend((f"    for (size_t i = 0; i < {size}; ++i)",
                      f"        output[{offset} + i] = {names[name]}[i];"))
        offset += size
    lines.extend(("    return FV_NN_OK;", "}", ""))
    return "\n".join(lines), {"temporary_stack_bytes": work, "output_elements": output_count,
                                "dead_nodes_removed": len(ir["nodes"]) - len(live),
                                "dead_node_elimination": eliminate_dead,
                                "zero_bias_nodes_removed": original_node_count - len(ir["nodes"]),
                                "workspace": plan,
                                "abi": "features:int8[1,N], flat-output:int64[]"}
