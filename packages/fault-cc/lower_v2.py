"""FaultCC native IR -> the 2.0 target's bound model compiler (fv2c) and streaming firmware (fw2) variants.

Variants are the bound firmware's own build flags. Paths the locked board target does not provide are refused:
certified heads (B8/B9) need SEQ_CERT=1, and PARAMS 0x90083128 has SEQ_CERT=0; software state (B7) needs
fv2_b7.c, which the manifest does not bind.
"""
from hashlib import sha256
from pathlib import Path

BOUND = Path(__file__).resolve().parent / "v2_bound"
FILES = {"v2/tools/fv2c.py": "fv2c.py", "v2/runtime/fw2/build.sh": "fw2/build.sh",
         "v2/runtime/fw2/crt0.S": "fw2/crt0.S", "v2/runtime/fw2/link.ld": "fw2/link.ld",
         "v2/runtime/fw2/fv2_main.c": "fw2/fv2_main.c"}
VARIANTS = ("state", "fast_gap", "epoch", "dense")
REFUSED = {"cert": "REJECTED: certified heads need SEQ_CERT=1; the locked target's PARAMS has SEQ_CERT=0",
           "b7": "REJECTED: software state (fv2_b7.c) is not bound by the locked manifest"}


def bound_tools(manifest):
    """Paths of the vendored compiler/firmware after checking each against the manifest."""
    declared = {name: digest for group in manifest["bound_files"].values() for name, digest in group.items()}
    for name, local in FILES.items():
        if declared.get(name) != sha256((BOUND / local).read_bytes()).hexdigest():
            raise ValueError(f"ABI_MISMATCH: vendored {name} differs from the locked manifest")
    return BOUND / "fv2c.py", BOUND / "fw2" / "build.sh"


def lower(ir):
    """Weights [cout][cin][k] (tap 0 = newest input), frame-major flat FC1, as the bound compiler reads them."""
    convs = []
    for layer in ir["convs"]:
        cin, taps = layer["input_channels"], layer["taps"]
        weight = [[[row[tap * cin + ci] for tap in range(taps)] for ci in range(cin)] for row in layer["weights"]]
        convs.append({"weight": weight, "bias": layer["bias"], "M": layer["multiplier"], "shift": layer["shift"],
                      "cin": cin, "cout": layer["channels"], "k": taps, "s": layer["stride"]})
    gap = ir["head"] == "gap"
    fc1, fc2 = ir["fc1"], ir["fc2"]
    return {"format": "faultcc-native-ir/1 lowered for fv2c",
            "arch": {"window": ir["input_window"], "head": ir["head"], "hidden": len(fc1["bias"]),
                     "classes": len(fc2["bias"]),
                     "convs": [{key: c[key] for key in ("cin", "cout", "k", "s")} for c in convs]},
            "convs": convs,
            "fc1": {"weight": fc1["weights"], "bias": fc1["bias"], "M": fc1["multiplier"], "shift": fc1["shift"],
                    "kind": "fc", "fan_in": len(fc1["weights"][0]), "input": "frame_sum" if gap else "frames"},
            "fc2": {"weight": fc2["weights"], "bias": fc2["bias"]},
            "classes": ir["classes"]}


def dense_chunks(ir):
    """B6: chunks of S samples resent per hop so the first head frame's receptive field is inside them."""
    convs, total = ir["convs"], ir["stride"]
    field, step = convs[0]["taps"], convs[0]["stride"]
    for layer in convs[1:]:
        field += (layer["taps"] - 1) * step
        step *= layer["stride"]
    return ir["frames"] + max(0, -(-(field - total) // total))


def variant(ir, kind, hop, hops, epoch_at=None):
    """(firmware flags, epoch hop or None, per-hop sample ranges the host feeds to the input FIFO)."""
    if kind in REFUSED:
        raise ValueError(REFUSED[kind])
    if kind not in VARIANTS:
        raise ValueError(f"UNSUPPORTED: firmware variant {kind}")
    if hop <= 0 or hop % ir["stride"]:
        raise ValueError("REJECTED: hop must be a positive multiple of the total stride")
    whole = [(0, hop * hops)]
    if kind == "state":
        return "", None, whole
    if kind == "fast_gap":
        if ir["head"] != "gap":
            raise ValueError("REJECTED: FAST_GAP needs a GAP head")
        return "-DFAST_GAP", None, whole
    if kind == "epoch":
        at = hops // 2 + 1 if epoch_at is None else epoch_at
        if not 0 < at < hops:
            raise ValueError("REJECTED: epoch hop must fall inside the stream")
        return f"-DEPOCH_AT={at}", at, whole
    count, total = dense_chunks(ir), ir["stride"]
    return (f"-DB6_DENSE -DB6_NCH={count}", None,
            [((h + 1) * hop - min(count, (h + 1) * hop // total) * total, (h + 1) * hop) for h in range(hops)])
