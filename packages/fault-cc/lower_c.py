"""Lower the validated integer graph to a freestanding FaultNN C entry point."""
from math import prod


def lower(ir):
    tensors = ir["tensors"]
    names = {name: f"tensor_{i}" for i, name in enumerate(tensors)}
    names[ir["input"]] = "features"
    used = set(ir["outputs"])
    live = []
    for node in reversed(ir["nodes"]):
        if node["output"] in used:
            live.append(node)
            used.update(node["inputs"])
    live.reverse()
    work = sum(prod(tensors[node["output"]]["shape"]) * (8 if node["op"] == "ArgMax" else 4)
               for node in live)
    if work > 512:
        raise ValueError("intermediate workspace exceeds the v1 C lowering stack budget")
    output_count = sum(prod(tensors[name]["shape"]) for name in ir["outputs"])
    weights = {node["inputs"][1] for node in live if node["op"] == "MatMulInteger"}
    constants = [name for name, info in tensors.items() if name in used and "constant" in info]
    lines = ['#include "fault_nn.h"', ""]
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
    for node in live:
        out = names[node["output"]]
        left = names[node["inputs"][0]]
        count = prod(tensors[node["output"]]["shape"])
        op = node["op"]
        if op == "MatMulInteger":
            right = names[node["inputs"][1]]
            width = tensors[node["inputs"][0]]["shape"][1]
            lines.extend((f"    int32_t {out}[{count}];", f"    for (size_t i = 0; i < {count}; ++i) {{",
                          f"        if (fv_nn_dot((fv_nn_i8){{{left}, {width}}},",
                          f"                      (fv_nn_i8){{{right} + i * {width}, {width}}}, 0, &{out}[i]))",
                          "            return FV_NN_INVALID;", "    }"))
        elif op == "Add":
            right = names[node["inputs"][1]]
            lines.extend((f"    int32_t {out}[{count}];", f"    for (size_t i = 0; i < {count}; ++i)",
                          f"        {out}[i] = {left}[i] + {right}[i];"))
        else:
            width = tensors[node["inputs"][0]]["shape"][1]
            lines.extend((f"    size_t {out}_index;", f"    if (fv_nn_argmax_i32((fv_nn_i32){{{left}, {width}}}, &{out}_index))",
                          "        return FV_NN_INVALID;", f"    int64_t {out}[1] = {{(int64_t){out}_index}};"))
    offset = 0
    for name in ir["outputs"]:
        size = prod(tensors[name]["shape"])
        lines.extend((f"    for (size_t i = 0; i < {size}; ++i)",
                      f"        output[{offset} + i] = {names[name]}[i];"))
        offset += size
    lines.extend(("    return FV_NN_OK;", "}", ""))
    return "\n".join(lines), {"temporary_stack_bytes": work, "output_elements": output_count,
                                "dead_nodes_removed": len(ir["nodes"]) - len(live),
                                "abi": "features:int8[1,N], flat-output:int64[]"}
