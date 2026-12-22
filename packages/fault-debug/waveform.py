"""Extract selected four-state waveform changes with the pinned PyVCD tokenizer."""
from vcd.reader import TokenKind as Kind, VCDParseError, tokenize

FS_PER_UNIT = {"fs": 1, "ps": 10**3, "ns": 10**6, "us": 10**9, "ms": 10**12, "s": 10**15}
IDENTIFIERS = 100_000


def normalize(raw, width):
    value = format(raw, "b") if isinstance(raw, int) else raw.lower()
    if not value or len(value) > width or any(bit not in "01xz" for bit in value):
        raise ValueError("waveform value exceeds its width or uses unsupported states")
    padding = value[0] if value[0] in "xz" else "0"
    return value.rjust(width, padding)


def inspect(path, signals, limit, end_fs=None):
    if (not 0 < len(signals) <= 32 or len(set(signals)) != len(signals) or not 1 <= limit <= 10_000
            or path.stat().st_size > 256 * 1024**2 or (end_fs is not None and end_fs < 0)):
        raise ValueError("waveform exceeds file, signal or output limits")
    selected = set(signals)
    hierarchy, names, widths, by_code = [], {}, {}, {}
    frame, multiplier = 0, None
    header, dump = True, None
    changes, dump_controls = [], []
    count = 0
    try:
        with path.open("rb") as stream:
            for token in tokenize(stream):
                kind = token.kind
                if kind in (Kind.DATE, Kind.COMMENT, Kind.VERSION):
                    continue
                if header:
                    if kind == Kind.TIMESCALE and multiplier is None:
                        unit = token.timescale
                        if unit.unit.value not in FS_PER_UNIT or unit.magnitude not in (1, 10, 100):
                            raise ValueError("unsupported VCD timescale")
                        multiplier = unit.magnitude * FS_PER_UNIT[unit.unit.value]
                    elif kind == Kind.SCOPE:
                        if len(hierarchy) >= 256:
                            raise ValueError("VCD hierarchy depth exceeds 256")
                        hierarchy.append(token.scope.ident)
                    elif kind == Kind.UPSCOPE and hierarchy:
                        hierarchy.pop()
                    elif kind == Kind.VAR:
                        var = token.var
                        name = ".".join((*hierarchy, var.reference))
                        if isinstance(var.bit_index, int):
                            name += f"[{var.bit_index}]"
                        declared_width = widths.setdefault(var.id_code, var.size)
                        if len(widths) > IDENTIFIERS:
                            raise ValueError(f"VCD identifier count exceeds {IDENTIFIERS:,}")
                        if declared_width != var.size:
                            raise ValueError("conflicting VCD alias widths")
                        if name in selected:
                            if (name in names or not 1 <= var.size <= 4096
                                    or var.type_.value in ("real", "realtime", "string", "event")):
                                raise ValueError(f"unsupported or ambiguous signal: {name}")
                            names[name] = var.size
                            by_code.setdefault(var.id_code, []).append(name)
                    elif kind == Kind.ENDDEFINITIONS and multiplier is not None and not hierarchy:
                        if names.keys() != selected:
                            raise ValueError("selected VCD signal is missing")
                        header = False
                    else:
                        raise ValueError("unsupported or incomplete VCD header")
                    continue
                if kind == Kind.CHANGE_TIME and dump is None:
                    time = token.time_change * multiplier
                    if time < frame:
                        raise ValueError("VCD timestamps moved backwards")
                    frame = time
                elif kind in (Kind.DUMPVARS, Kind.DUMPALL, Kind.DUMPON, Kind.DUMPOFF) and dump is None:
                    dump = kind
                    if kind in (Kind.DUMPON, Kind.DUMPOFF):
                        if len(dump_controls) >= 10_000:
                            raise ValueError("too many VCD dump transitions")
                        dump_controls.append({"time_fs": frame, "enabled": kind == Kind.DUMPON})
                elif kind == Kind.END and dump is not None:
                    dump = None
                elif kind in (Kind.CHANGE_SCALAR, Kind.CHANGE_VECTOR, Kind.CHANGE_REAL, Kind.CHANGE_STRING):
                    code, raw = token.data
                    if code not in widths:
                        raise ValueError("undeclared VCD identifier")
                    for name in by_code.get(code, []):
                        if kind not in (Kind.CHANGE_SCALAR, Kind.CHANGE_VECTOR) or (kind == Kind.CHANGE_SCALAR and
                                                                                 names[name] != 1):
                            raise ValueError("VCD value type differs from the selected signal")
                        value = normalize(raw, names[name])
                        if count < limit:
                            changes.append({"time_fs": frame, "signal": name, "value": value})
                        count += 1
                else:
                    raise ValueError("unsupported VCD command or unterminated dump block")
    except VCDParseError as error:
        raise ValueError(f"VCD parse error: {error}") from error
    if header or dump is not None or (end_fs is not None and frame != end_fs):
        raise ValueError("truncated VCD or unexpected final timestamp")
    return {"time_unit": "fs", "tick_fs": multiplier, "last_time_fs": frame, "signal_widths": names,
            "changes": changes, "omitted_changes": count - len(changes), "dump_controls": dump_controls}
