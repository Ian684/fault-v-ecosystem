"""Plan non-overlapping INT32 activation lifetimes for the v1 C backend."""
from math import prod


def live_schedule(ir):
    used = set(ir["outputs"])
    live = []
    for node in reversed(ir["nodes"]):
        if node["output"] in used:
            live.append(node)
            used.update(node["inputs"])
    return list(reversed(live)), used


def allocate(ir, mode, *, eliminate_dead=True):
    if mode not in {"sequential", "reuse"}:
        raise ValueError("invalid workspace allocation mode")
    if eliminate_dead:
        nodes, used = live_schedule(ir)
    else:
        nodes, used = ir["nodes"], set(ir["tensors"])
    last = {}
    for at, node in enumerate(nodes):
        for operand in node["inputs"]:
            last[operand] = at
    last.update({name: len(nodes) for name in ir["outputs"]})
    peak = 0
    regions = {}
    for at, node in enumerate(nodes):
        name = node["output"]
        # ArgMax's bounded index is INT32 in workspace and sign-extends on output.
        size = 4 * prod(ir["tensors"][name]["shape"])
        offset = peak
        if mode == "reuse":
            offset = 0
            live = sorted((item["offset"], item["bytes"]) for item in regions.values()
                          if item["last_use"] >= at)
            for start, length in live:
                if offset + size <= start:
                    break
                offset = max(offset, start + length)
        regions[name] = {"offset": offset, "bytes": size, "first_use": at, "last_use": last.get(name, at)}
        peak = max(peak, offset + size)
    validate(regions, peak)
    return nodes, used, {"mode": mode, "peak_bytes": peak, "tensors": regions}


def validate(regions, peak):
    allocations = list(regions.values())
    for left in allocations:
        if (left["offset"] < 0 or left["bytes"] <= 0 or left["offset"] % 4 or left["bytes"] % 4
                or left["offset"] + left["bytes"] > peak or left["first_use"] > left["last_use"]):
            raise ValueError("invalid workspace allocation bounds or lifetime")
    for current, left in enumerate(allocations):
        for right in allocations[current + 1:]:
            live = max(left["first_use"], right["first_use"]) <= min(left["last_use"], right["last_use"])
            overlap = max(left["offset"], right["offset"]) < min(
                left["offset"] + left["bytes"], right["offset"] + right["bytes"])
            if live and overlap:
                raise ValueError("live workspace allocations overlap")
