"""Select a compile-time backend from exact-shape RTL measurements."""
from math import prod


def measurement_key(operator, shape):
    widths = {"dot": 1, "dense": 2, "conv": 6}
    if operator not in widths or len(shape) != widths[operator]:
        raise ValueError("invalid operator or shape rank")
    dimensions = shape[:-1] if operator == "conv" else shape
    if any(type(value) is not int or not 1 <= value <= 16384 for value in dimensions):
        raise ValueError("invalid v1 kernel dimensions")
    if operator == "dot":
        (length,) = shape
        key = ["DOT", length, 1, length, 1, 1, False]
        sizes = (length, length, 4)
    elif operator == "dense":
        length, filters = shape
        key = ["DENSE", length, 1, length, filters, 1, False]
        sizes = (length, length * filters, 5 * filters)
    else:
        frames, channels, taps, filters, stride, causal = shape
        if type(causal) is not int or causal not in (0, 1) or (not causal and taps > frames):
            raise ValueError("invalid v1 convolution shape or padding")
        output_frames = 1 + ((frames - 1) if causal else (frames - taps)) // stride
        key = ["CONV", frames, channels, taps, filters, stride, bool(causal)]
        sizes = (frames * channels, prod((taps, channels, filters)), filters * (4 + output_frames))
    if sum(sizes) > 15 * 1024:
        raise ValueError("kernel operands and output exceed the v1 static DMEM budget")
    return key


def select(profile, lock, operator, shape, receipt=None):
    key = measurement_key(operator, shape)
    plan = {"backend": "scalar", "cflags": [], "workspace_bytes": 0, "cycles": None,
            "reason": "No exact-shape RTL measurement for this target"}
    if operator == "dot":
        (length,) = shape
        if profile["id"] == "fv1-asic-core" and 0 < length <= 4096 and length % 4 == 0:
            plan["dma_candidate"] = {
                "workspace_bytes": length, "measured_cycles": None, "auto_select": False,
                "requirements": "word-aligned application DMEM input, exclusive DMA and scratch ownership",
            }
    if receipt is None or (receipt["hardware_commit"], receipt["contract_sha256"]) != (
            profile["hardware_commit"], lock["contract_sha256"]):
        return plan
    if type(receipt["exit"]) is not int or receipt["exit"] != 0:
        raise ValueError("kernel benchmark receipt did not pass")
    matches = [item for item in receipt["cycle_rows"] if item["shape"] == key]
    if not matches:
        return plan
    if len(matches) != 1:
        raise ValueError("ambiguous timing for exact kernel shape")
    cycles = {name: matches[0][f"{name}_cycles"] for name in ("scalar", "packed")}
    if any(type(value) is not int or value <= 0 for value in cycles.values()):
        raise ValueError("invalid measured cycle count")
    capabilities = {op["name"] for op in profile["isa"]["custom"]}
    packed = {"DOT4", "RQNT8"} <= capabilities and cycles["packed"] < cycles["scalar"]
    return {**plan, "backend": "packed" if packed else "scalar",
            "cflags": ["-DFAULT_NN_V1_PACKED"] if packed else [],
            "cycles": cycles, "reason": "Exact-shape ASIC RTL measurement"}
