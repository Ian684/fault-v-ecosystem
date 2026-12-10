"""Streaming INT8 reference for the 2.0 numeric contract `faultv2-int8-causal-conv1d-v0`.

Written from the contract text (global-time causal Conv1D, zero only at negative indices, RQNT8 round half away
from zero, frame-major FC1 features, exact int32 FC2, argmax ties to the lowest index), independently of the
hardware repository's oracle and of FaultSim. Input is FaultCC's native IR (convolution weights flattened
tap-major: index = tap * cin + channel, tap 0 = the newest input).
"""


def rqnt8(acc, multiplier, shift):
    scaled = acc * multiplier
    magnitude = (abs(scaled) + (1 << (shift - 1))) >> shift
    value = magnitude if scaled >= 0 else -magnitude
    return max(-128, min(127, value))


def relu_rq(acc, multiplier, shift):
    return max(0, rqnt8(acc, multiplier, shift))


def conv_layer(inputs, layer):
    """inputs[n][ci] for n = 0..len-1 (negative indices are 0); returns outputs for every n with n*s+s-1 < len."""
    k, s, cin, cout = layer["taps"], layer["stride"], layer["input_channels"], layer["channels"]
    count = len(inputs) // s
    out = []
    for n in range(count):
        newest = n * s + s - 1
        row = []
        for co in range(cout):
            acc = layer["bias"][co]
            weights = layer["weights"][co]
            for tap in range(k):
                index = newest - tap
                if index < 0:
                    continue
                frame = inputs[index]
                base = tap * cin
                for ci in range(cin):
                    acc += weights[base + ci] * frame[ci]
            row.append(relu_rq(acc, layer["multiplier"], layer["shift"]))
        out.append(row)
    return out


def head(ir, frames):
    """frames: the last T last-layer frames, oldest first. Returns (logits, class, hidden)."""
    fc1, fc2 = ir["fc1"], ir["fc2"]
    if ir["head"] == "gap":
        channels = len(frames[0])
        features = [sum(frame[c] for frame in frames) for c in range(channels)]
    else:
        features = [value for frame in frames for value in frame]
    hidden = [relu_rq(b + sum(w * f for w, f in zip(row, features, strict=True)), fc1["multiplier"], fc1["shift"])
              for row, b in zip(fc1["weights"], fc1["bias"], strict=True)]
    logits = [b + sum(w * h for w, h in zip(row, hidden, strict=True))
              for row, b in zip(fc2["weights"], fc2["bias"], strict=True)]
    best = max(range(len(logits)), key=lambda index: (logits[index], -index))
    return logits, best, hidden


def stream(ir, samples, hop, epoch_at=None):
    """Per-hop (logits, class, hidden) for an int8 stream; hop h ends at sample (h+1)*hop - 1.

    Under the global-time semantics a frame's value depends only on samples of its own epoch, so each epoch's
    layer series is computed once and every hop reads its last T frames (frames before index 0 are 0).
    With epoch_at = e the stream restarts at hop e: sample 0 of the new epoch is sample e*hop.
    """
    total, frames_needed = ir["stride"], ir["frames"]
    if hop <= 0 or hop % total:
        raise ValueError("REJECTED: hop must be a positive multiple of the total stride")
    hops = len(samples) // hop
    bounds = [(0, hops)] if epoch_at is None or not 0 < epoch_at < hops else [(0, epoch_at), (epoch_at, hops)]
    zero = [0] * ir["convs"][-1]["channels"]
    results = []
    for first, last in bounds:
        series = [[value] for value in samples[first * hop:last * hop]]
        for layer in ir["convs"]:
            series = conv_layer(series, layer)
        for h in range(first, last):
            count = (h + 1 - first) * hop // total
            window = [series[n] if n >= 0 else zero for n in range(count - frames_needed, count)]
            results.append(head(ir, window))
    return results
