"""FaultCC native IR -> the 2.0 target's bound model compiler (fv2c) and streaming firmware (fw2) variants.

Variants are the bound firmware's own build flags. Paths the locked board target does not provide are refused:
certified heads (B8/B9) need SEQ_CERT=1, and PARAMS 0x90083128 has SEQ_CERT=0; software state (B7) needs
fv2_b7.c, which the manifest does not bind.
"""
from hashlib import sha256
from pathlib import Path

BOUND = Path(__file__).resolve().parent / "v2_bound"
# One vendored set per locked 2.0 target (ADR 0041): k4_75 and fv2-pynq-h2t-k4_62, whose fv2c.py differs.
BOUND_SETS = (BOUND, Path(__file__).resolve().parent / "v2_bound_h2t")
FILES = {"v2/tools/fv2c.py": "fv2c.py", "v2/runtime/fw2/build.sh": "fw2/build.sh",
         "v2/runtime/fw2/crt0.S": "fw2/crt0.S", "v2/runtime/fw2/link.ld": "fw2/link.ld",
         "v2/runtime/fw2/fv2_main.c": "fw2/fv2_main.c"}
VARIANTS = ("state", "fast_gap", "epoch", "dense")
REFUSED = {"cert": "REJECTED: certified heads need SEQ_CERT=1; the locked target's PARAMS has SEQ_CERT=0",
           "b7": "REJECTED: software state (fv2_b7.c) is not bound by the locked manifest"}


def bound_tools(manifest):
    """Paths of the vendored compiler/firmware after checking each against the manifest."""
    declared = {name: digest for group in manifest["bound_files"].values() for name, digest in group.items()}
    for bound in BOUND_SETS:
        if all(declared.get(name) == sha256((bound / local).read_bytes()).hexdigest() for name, local in FILES.items()):
            return bound / "fv2c.py", bound / "fw2" / "build.sh"
    raise ValueError("ABI_MISMATCH: no vendored compiler/firmware set matches the locked manifest")


def _check_frame_bytes(frame_bytes):
    # f7272017:v2/rtl/state/fv2_seq.sv:86,109 stores only 8 bits of r_fb (fv2c.py:155-158 uses Cout).
    if frame_bytes >= 256:
        raise ValueError(f"REJECTED: ring frame bytes {frame_bytes} exceed the sequencer limit of 255")


def lower(ir):
    """Weights [cout][cin][k] (tap 0 = newest input), frame-major flat FC1, as the bound compiler reads them."""
    convs = []
    for i, layer in enumerate(ir["convs"]):
        cin, taps, cout, stride = layer["input_channels"], layer["taps"], layer["channels"], layer["stride"]
        _check_frame_bytes(cout)
        # f7272017:v2/rtl/state/fv2_seq.sv:94,119 stores conv stride in 8-bit l_s (fv2c.py:152).
        if stride >= 256:
            raise ValueError(f"REJECTED: conv{i} stride {stride} exceeds the sequencer limit of 255")
        # f7272017:v2/rtl/state/fv2_seq.sv:154,163-165,323 checks both ring offsets.
        # The first read starts at s-k, advances by s, and writes advance by one frame. This is an early compile-time
        # check of those offsets only; the sequencer still checks every slot at run time (fail 3, ALIGN).
        if (stride - taps) * cin % 4 or stride * cin % 4 or cout % 4:
            raise ValueError(f"REJECTED: conv{i} ALIGN needs word-aligned input and output ring offsets")
        weight = [[[row[tap * cin + ci] for tap in range(taps)] for ci in range(cin)] for row in layer["weights"]]
        convs.append({"weight": weight, "bias": layer["bias"], "M": layer["multiplier"], "shift": layer["shift"],
                      "cin": cin, "cout": cout, "k": taps, "s": stride})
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


def restart_before(ir, kind):
    """Samples before which the host must restart the stream, or None if it may run for ever.

    The bound firmware counts samples in 32 bits. When the count wraps, FAST_GAP skips one update of its running sum
    and every later class is wrong without an error, and a total stride that is not a power of two ends in BADCMD
    (tests/fuzz_v2_bound.py runs both). The other two variants are for comparisons and get the same limit.
    """
    return None if kind == "state" and ir["stride"].bit_count() == 1 else 1 << 32


def variant(ir, kind, hop, hops, epoch_at=None):
    """(firmware flags, epoch hop or None, per-hop sample ranges the host feeds to the input FIFO)."""
    if kind in REFUSED:
        raise ValueError(REFUSED[kind])
    if kind not in VARIANTS:
        raise ValueError(f"UNSUPPORTED: firmware variant {kind}")
    if hop <= 0 or hop % ir["stride"]:
        raise ValueError("REJECTED: hop must be a positive multiple of the total stride")
    # f7272017:v2/tools/fv2c.py:162-179 encodes hop/S in l_s for flat FC1; GAP computes FC1 on the CPU.
    if ir["head"] == "flat" and hop // ir["stride"] >= 256:
        raise ValueError(f"REJECTED: flat head hop/S {hop // ir['stride']} exceeds the sequencer limit of 255")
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
