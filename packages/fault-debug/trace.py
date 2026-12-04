"""Validate and align FaultSim JSONL traces in architectural retirement order."""
from collections import deque
from contextlib import closing
from itertools import zip_longest
import re


def read_records(path, read_json):
    expected, halted = 0, False
    with path.open("rb") as stream:
        if not (header := stream.readline(1 << 20)).endswith(b"\n"):
            raise ValueError("missing, oversized or truncated trace header")
        identity = read_json(header)
        if (not isinstance(identity, dict) or identity.get("type") != "header"
                or identity.get("schema") != "fault-v-trace/1"
                or not isinstance(identity.get("target"), str)
                or any(not re.fullmatch(r"[0-9a-f]{64}", str(identity.get(key)))
                       for key in ("contract_sha256", "package_sha256"))):
            raise ValueError("unsupported trace header")
        yield identity
        while line := stream.readline(1 << 20):
            if halted or not line.endswith(b"\n"):
                raise ValueError("extra, oversized or truncated trace record")
            event = read_json(line)
            if not isinstance(event, dict) or type(event.get("seq")) is not int or event["seq"] != expected:
                raise ValueError(f"trace record sequence differs at {expected}")
            if event.get("type") == "commit":
                if (expected >= 1_000_000
                        or any(type(event.get(field)) is not int or not 0 <= event[field] <= 0xFFFFFFFF
                               for field in ("pc", "insn", "value"))
                        or event["pc"] & 3 or type(event.get("rd")) is not int or not 0 <= event["rd"] <= 31
                        or type(event.get("write")) is not bool or event["write"] != bool(event["rd"])
                        or (not event["write"] and event["value"] != 0)):
                    raise ValueError(f"invalid retirement at {expected}")
                expected += 1
            elif event.get("type") == "halt":
                if (not isinstance(event.get("halt"), list) or len(event["halt"]) != 3
                        or any(type(value) is not int or not 0 <= value <= 0xFFFFFFFF for value in event["halt"])
                        or not isinstance(event.get("output"), dict)
                        or any(type(value) is not int or not 0 <= value <= 0xFFFFFFFF
                               for value in event["output"].values())
                        or any(not isinstance(event.get(key), list)
                               for key in ("dma_transactions", "accelerator_transactions"))):
                    raise ValueError("invalid terminal trace record")
                halted = True
                for name in ("dma_transactions", "accelerator_transactions"):
                    if any(not isinstance(item, list) or len(item) != 3 or item[0] not in ("read", "write")
                           or any(type(value) is not int or not 0 <= value <= 0xFFFFFFFF for value in item[1:])
                           for item in event[name]):
                        raise ValueError(f"invalid {name}")
            else:
                raise ValueError("unsupported trace record type")
            yield event
    if not halted:
        raise ValueError("truncated trace has no terminal record")


def difference(left, right, prefix=""):
    if type(left) is not type(right):
        return prefix or "$"
    if isinstance(left, dict):
        for field in sorted(left.keys() | right.keys()):
            key = f"{prefix}.{field}" if prefix else field
            if field not in left or field not in right:
                return key
            if left[field] != right[field] or type(left[field]) is not type(right[field]):
                return difference(left[field], right[field], key)
    elif isinstance(left, list):
        for index, (a, b) in enumerate(zip(left, right, strict=False)):
            if a != b or type(a) is not type(b):
                return difference(a, b, f"{prefix}[{index}]")
        if len(left) != len(right):
            return f"{prefix}[{min(len(left), len(right))}]"
    return prefix or "$"


def compare(left, right, read_json):
    a, b = read_records(left, read_json), read_records(right, read_json)
    with closing(a), closing(b):
        header = next(a)
        if header != next(b):
            raise ValueError("trace target, package or schema identity differs")
        history = deque(maxlen=8)
        first = None
        for index, (before, after) in enumerate(zip_longest(a, b)):
            if first is not None:
                continue
            if before != after:
                first = {"sequence": index, "field": difference(before, after),
                         "left": before, "right": after, "preceding_equal": list(history)}
            else:
                history.append(before)
    return {"identity": header, "equal": first is None, "first_difference": first}
