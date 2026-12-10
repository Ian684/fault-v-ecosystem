"""Vectorized integer and float references for the frozen causal Conv1D models.

Written from the frozen numeric contract (faultv2-int8-causal-conv1d-v0, sections 1-3), not from the
hardware project's stream engine or oracle. Batched numpy keeps a full test split tractable.
"""
import numpy as np
from numpy.lib.stride_tricks import sliding_window_view


def relu_rqnt8(acc, multiplier, shift):
    """RQNT8 on int64 arrays: exact acc*M, round half away from zero by magnitude, clamp, then ReLU."""
    acc = np.asarray(acc, dtype=np.int64)
    if not (0 < multiplier < 1 << 15 and 0 < shift <= 31):
        raise ValueError("requantization parameters outside the RQNT8 fields")
    if np.abs(acc).max(initial=0) >= 1 << 47:
        raise OverflowError("accumulator exceeds the exact 48-bit product range")
    scaled = acc * multiplier
    magnitude = (np.abs(scaled) + (1 << (shift - 1))) >> shift
    value = np.where(scaled < 0, -magnitude, magnitude)
    return np.clip(value, 0, 127)


def _conv(stream, weight, bias, stride):
    """stream (B, Cin, L). Output n reads stream[n*s + s - 1 - i] for tap i; negative indices are zero."""
    cout, cin, taps = weight.shape
    if stream.shape[1] != cin or taps < stride:
        raise ValueError("layer shape does not match its input")
    count = stream.shape[2] // stride
    padded = np.concatenate([np.zeros(stream.shape[:2] + (taps - stride,), stream.dtype), stream], axis=2)
    # padded[n*s + j] is global index n*s + j - (k - s); tap i = k - 1 - j.
    windows = sliding_window_view(padded, taps, axis=2)[:, :, ::stride][:, :, :count]
    return np.einsum("bcnj,ocj->bon", windows, weight[:, :, ::-1], optimize=True) + bias[None, :, None]


def integer_layers(model, stream):
    """All three layer outputs for int8 streams (B, L). Returns the last-layer frames (B, C, L // S)."""
    x = np.asarray(stream, dtype=np.int64)[:, None, :]
    for layer in model["convs"]:
        weight = np.asarray(layer["weight"], dtype=np.int64)
        if weight.shape != (layer["cout"], layer["cin"], layer["k"]) or np.abs(weight).max() > 127:
            raise ValueError("frozen layer weight shape or INT8 range differs")
        x = relu_rqnt8(_conv(x, weight, np.asarray(layer["bias"], dtype=np.int64), layer["s"]),
                       layer["M"], layer["shift"])
    return x


def integer_head(model, frames):
    """frames (B, C, T) -> (logits (B, K) int64, class (B,), hidden (B, H))."""
    head = model["fc1"]
    if head.get("input") == "frame_sum":
        features = frames.sum(axis=2)
    else:
        features = frames.transpose(0, 2, 1).reshape(frames.shape[0], -1)  # frame-major f*C + c
    w1 = np.asarray(head["weight"], dtype=np.int64)
    hidden = relu_rqnt8(features @ w1.T + np.asarray(head["bias"], dtype=np.int64), head["M"], head["shift"])
    logits = hidden @ np.asarray(model["fc2"]["weight"], dtype=np.int64).T + np.asarray(model["fc2"]["bias"], dtype=np.int64)
    if np.abs(logits).max(initial=0) >= 1 << 31:
        raise OverflowError("logit exceeds int32")
    return logits, logits.argmax(axis=1), hidden  # argmax returns the lowest index on ties


def geometry(model):
    stride = 1
    for layer in model["convs"]:
        stride *= layer["s"]
    window = model["arch"]["window"]
    if window % stride:
        raise ValueError("window is not a multiple of the total stride")
    return stride, window // stride


def windows_at(model, frames, ends):
    """Select the T last-layer frames ending at each window end t; (t + 1) must be a multiple of S."""
    stride, count = geometry(model)
    picks = []
    for end in ends:
        if (end + 1) % stride:
            raise ValueError("window end not aligned to the total stride")
        last = (end + 1) // stride
        if last > frames.shape[-1]:
            raise IndexError("window reaches future samples")
        block = frames[..., max(last - count, 0):last]
        if block.shape[-1] < count:  # frames before index 0 are zero
            block = np.concatenate([np.zeros(block.shape[:-1] + (count - block.shape[-1],), block.dtype), block], axis=-1)
        picks.append(block)
    return picks


def float_forward(state, arch_convs, segments):
    """FP32 network on float segments (B, L): causal left pad k-s per layer, ReLU, last T frames, head."""
    x = np.asarray(segments, dtype=np.float64)[:, None, :]
    for index, layer in enumerate(arch_convs):
        weight = state[f"convs.{index}.weight"].astype(np.float64)
        bias = state[f"convs.{index}.bias"].astype(np.float64)
        taps, stride = layer["k"], layer["s"]
        padded = np.concatenate([np.zeros(x.shape[:2] + (taps - stride,)), x], axis=2)
        count = (padded.shape[2] - taps) // stride + 1
        windows = sliding_window_view(padded, taps, axis=2)[:, :, ::stride][:, :, :count]
        x = np.maximum(np.einsum("bcnj,ocj->bon", windows, weight, optimize=True) + bias[None, :, None], 0)
    return x


def float_head(state, frames, count, head):
    tail = frames[:, :, -count:]
    features = tail.mean(axis=2) if head == "gap" else tail.transpose(0, 2, 1).reshape(tail.shape[0], -1)
    hidden = np.maximum(features @ state["fc1.weight"].astype(np.float64).T + state["fc1.bias"], 0)
    return hidden @ state["fc2.weight"].astype(np.float64).T + state["fc2.bias"]


def macro_f1(matrix):
    scores = []
    for k in range(matrix.shape[0]):
        tp = matrix[k, k]
        precision = tp / max(matrix[:, k].sum(), 1)
        recall = tp / max(matrix[k, :].sum(), 1)
        scores.append(0.0 if precision + recall == 0 else 2 * precision * recall / (precision + recall))
    return float(np.mean(scores))


def confusion(labels, predictions, classes):
    matrix = np.zeros((classes, classes), dtype=np.int64)
    np.add.at(matrix, (np.asarray(labels), np.asarray(predictions)), 1)
    return matrix
