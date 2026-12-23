"""A trained network as an ONNX file -> the INT8 network that FaultCC compiles, and how much the answers changed.

Reads what PyTorch and ONNX Runtime write: a chain of one to four Conv1D layers with ReLU and two fully connected layers, in
floating point or with QuantizeLinear/DequantizeLinear pairs. Batch normalization is folded into the layer before it. What
the hardware cannot run is refused with the reason; nothing is left out.

Two kinds of steps make the INT8 network. Exact ones change its form but no answer: taps, channels and hidden units of zeros
up to a multiple of four, another order of the features, a scale moved from one layer to the next. The others round:
weights and activations to 8 bits, scales to M / 2^shift. The report names the exact ones and measures the effect of the
rest: the file itself, run by ONNX's reference implementation, against the INT8 network on the same windows.
"""
from dataclasses import dataclass, replace
from hashlib import sha256
import json
from math import frexp

import numpy as np

from native import FORMAT, parse

MAX_FILE = 16 << 20
MAX_CONVS = 4                                              # the sequencer has five rings
PERCENTILES = (100, 99.99, 99.9, 99)                       # of an activation; larger values are cut off
CHUNK = 32                                                 # windows that are evaluated together


@dataclass
class Layer:
    name: str
    weight: np.ndarray                                     # [outputs, inputs, taps], oldest tap first; [outputs, inputs]
    bias: np.ndarray
    stride: int = 0
    pad: int = 0                                           # zeros before the first sample
    steps: tuple | None = None                             # (integers, scale), if the file holds this weight in 8 bits
    top: float | None = None                               # largest activation that the file's quantizer keeps
    cap: float = np.inf                                    # upper limit of a Clip
    relu: bool = False


@dataclass
class Network:
    window: int
    convs: list
    dense: list
    gap: bool
    frames: int
    scale: float | None                                    # of an input step, if the file quantizes its input
    logits: str                                            # name of the value before a Softmax
    notes: list

    @property
    def used(self):
        """Samples up to the end of the last frame. A stream has this frame when the last of them arrives."""
        last = self.frames - 1
        for layer in reversed(self.convs):
            last = last * layer.stride + layer.weight.shape[2] - 1 - layer.pad
        return last + 1

    @property
    def stride(self):
        return int(np.prod([layer.stride for layer in self.convs]))


def refuse(text):
    raise ValueError(f"UNSUPPORTED: {text}")


def evaluator(graph, **options):
    """ONNX's reference implementation. It has no QuantizeLinear and DequantizeLinear for files before opset 19; the newer
    ones do the same for the 8-bit types with one zero point."""
    from onnx.reference import ReferenceEvaluator
    from onnx.reference.ops.op_dequantize_linear import DequantizeLinear_19
    from onnx.reference.ops.op_quantize_linear import QuantizeLinear_19

    class DequantizeLinear(DequantizeLinear_19):
        op_domain = ""

        def _run(self, *args, axis=1, **newer):            # the evaluator also gives the attributes of later versions
            return super()._run(*args, axis=axis)

    class QuantizeLinear(QuantizeLinear_19):
        op_domain = ""

        def _run(self, *args, axis=1, **newer):
            return super()._run(*args, axis=axis)

    opsets = options.get("opsets") or {item.domain: item.version for item in graph.opset_import}
    old = [DequantizeLinear, QuantizeLinear] if opsets.get("", 19) < 19 else None
    return ReferenceEvaluator(graph, new_ops=old, **options)


class Reader:
    """Follows the one value that depends on the input through the graph. `index` says which element of the last layer's
    output each element of that value is, so every reshape, transpose and flatten is followed exactly."""

    def __init__(self, model):
        from onnx import numpy_helper
        graph = model.graph
        if model.functions or graph.sparse_initializer or len(graph.node) > 512:
            refuse("functions, sparse tensors or more than 512 nodes")
        if any(item.external_data for item in graph.initializer):
            refuse("weights in a separate file; export the model with its weights inside")
        self.opsets = {item.domain: item.version for item in model.opset_import}
        self.constants = {item.name: numpy_helper.to_array(item) for item in graph.initializer}
        self.steps = {}
        inputs = [item for item in graph.input if item.name not in self.constants]
        if len(inputs) != 1:
            refuse(f"{len(inputs)} inputs; one is needed")
        dims = [dim.dim_value if dim.HasField("dim_value") else 0 for dim in inputs[0].type.tensor_type.shape.dim]
        if len(dims) not in (2, 3) or dims[-1] < 1 or len(dims) == 3 and dims[1] != 1:
            refuse(f"input shape {dims}; one channel and a fixed length are needed: [batch, 1, samples] or [batch, samples]")
        self.window = dims[-1]
        self.flow, self.index = {inputs[0].name}, np.arange(self.window).reshape(1, *dims[1:])
        self.scale, self.convs, self.dense, self.gap, self.frames, self.notes = None, [], [], False, 0, []
        self.closed, self.logits = False, None
        for node in graph.node:
            self.node(node)
        if len(self.dense) != 2 or self.dense[-1].relu:
            refuse(f"{len(self.dense)} fully connected layers; the head has a hidden layer with ReLU and an output layer")
        if not self.flow & {item.name for item in graph.output}:
            refuse("the last value of the chain is not an output of the graph")

    def network(self):
        return Network(self.window, self.convs, self.dense, self.gap, self.frames, self.scale, self.logits, self.notes)

    @property
    def layer(self):
        return (self.dense or self.convs or [None])[-1]

    def constant(self, name):
        if name not in self.constants:
            refuse(f"{name} depends on the input; weights and shapes must be constants")
        return self.constants[name]

    def node(self, node):
        from onnx import helper
        if node.domain not in ("", "ai.onnx"):
            refuse(f"operator {node.domain}.{node.op_type}; export standard ONNX (for a quantized model the QDQ format)")
        names = [name for name in node.input if name]
        if node.op_type == "Shape" and self.flow & set(names):
            self.constants[node.output[0]] = np.array(self.index.shape, dtype=np.int64)
        elif not self.flow & set(names):
            self.fold(node, names)
        else:
            if node.input[0] not in self.flow:
                if node.op_type != "Add":
                    refuse(f"{node.op_type} {node.name}: the input is not the first operand")
                node.input[0], node.input[1] = node.input[1], node.input[0]
            attributes = {item.name: helper.get_attribute_value(item) for item in node.attribute}
            method = getattr(self, "on_" + node.op_type.lower(), None)
            if method is None:
                refuse(f"operator {node.op_type} {node.name}")
            if self.closed:
                refuse(f"{node.op_type} {node.name} after the class")
            method(node, attributes)
            self.flow = {node.output[0]}

    def fold(self, node, names):
        """A node without the input: its value, computed by ONNX's own reference implementation."""
        values = evaluator(node, opsets=self.opsets).run(None, {name: self.constant(name) for name in names})
        self.constants.update(zip(node.output, values))
        if node.op_type == "DequantizeLinear":
            zero = self.constant(node.input[2]) if len(node.input) > 2 else np.int8(0)
            integers, scale = self.constant(node.input[0]), self.constant(node.input[1])
            if integers.dtype == np.int8 and np.size(scale) == 1 and not np.any(zero):
                self.steps[node.output[0]] = integers, float(np.ravel(scale)[0])
        elif node.op_type in ("Transpose", "Reshape", "Identity", "Unsqueeze", "Squeeze") and names and names[0] in self.steps:
            integers, scale = self.steps[names[0]]
            moved, = evaluator(node, opsets=self.opsets).run(
                None, {names[0]: integers, **{name: self.constant(name) for name in names[1:]}})
            self.steps[node.output[0]] = moved, scale

    # ----- operators on the value that depends on the input
    def on_quantizelinear(self, node, attributes):
        scale = self.constant(node.input[1])
        zero = self.constant(node.input[2]) if len(node.input) > 2 else np.uint8(0)
        if np.size(scale) != 1 or np.asarray(zero).dtype not in (np.int8, np.uint8):
            refuse(f"{node.name}: activations need one 8-bit scale for the whole tensor")
        scale, limits = float(np.ravel(scale)[0]), np.iinfo(np.asarray(zero).dtype)
        low, high = ((limit - int(np.ravel(zero)[0])) * scale for limit in (limits.min, limits.max))
        if self.layer is None:
            self.scale = max(high / 127, -low / 128)
        elif self.dense or not self.gap:                   # the hardware adds the frames up without rounding the mean
            self.layer.top = high
            if low == 0 and len(self.dense) < 2:
                self.layer.relu = True                     # a quantizer without negative steps is the ReLU

    def on_dequantizelinear(self, node, attributes):
        pass

    on_identity = on_dropout = on_dequantizelinear

    def on_relu(self, node, attributes):
        if self.layer is None or self.layer.relu or self.gap and not self.dense:
            refuse(f"{node.op_type} {node.name} without a layer before it")
        self.layer.relu = True

    def on_clip(self, node, attributes):
        low, high = (float(self.constant(name)) if name else None for name in [*node.input[1:], "", ""][:2])
        if low != 0:
            refuse(f"Clip {node.name}: the lower limit must be 0")
        self.on_relu(node, attributes)
        self.layer.cap = np.inf if high is None else high

    def rearranged(self, node, attributes):
        feeds = {node.input[0]: self.index, **{name: self.constant(name) for name in node.input[1:] if name}}
        self.index, = evaluator(node, opsets=self.opsets).run(None, feeds)
        if self.index.shape[0] != 1:
            refuse(f"{node.op_type} {node.name} mixes the windows of a batch")

    on_reshape = on_transpose = on_flatten = on_squeeze = on_unsqueeze = rearranged

    def channels_first(self, node):
        """The value must be [1, channels, frames] in the order of the last layer."""
        if self.index.ndim != 3 or (self.index.ravel() != np.arange(self.index.size)).any():
            refuse(f"{node.op_type} {node.name} needs [batch, channels, samples] in the order of the layer before")
        return self.index.shape[1:]

    def finished(self, node):
        if self.layer is not None and not self.layer.relu:
            refuse(f"{node.op_type} {node.name}: there is no ReLU after {self.layer.name}")

    def on_pad(self, node, attributes):
        mode = attributes.get("mode", b"constant")
        pads = np.ravel(self.constant(node.input[1]))
        value = self.constant(node.input[2]) if len(node.input) > 2 and node.input[2] else 0
        axes = np.ravel(self.constant(node.input[3])) % self.index.ndim if len(node.input) > 3 else np.arange(self.index.ndim)
        before = dict(zip(axes.tolist(), pads[:len(axes)].tolist()))
        left = before.pop(self.index.ndim - 1, 0)
        if mode != b"constant" or np.any(value) or any(before.values()) or pads[len(axes):].any() or left < 0:
            refuse(f"Pad {node.name}: only zeros before the first sample; the samples after the window are not there yet")
        self.waiting = left

    waiting = 0

    def on_conv(self, node, attributes):
        channels, length = self.channels_first(node)
        self.finished(node)
        weight, steps = self.constant(node.input[1]), self.steps.get(node.input[1])
        if self.dense or self.gap or weight.ndim != 3 or len(self.convs) == MAX_CONVS:
            refuse(f"Conv {node.name}: one to {MAX_CONVS} Conv1D layers, then the head")
        if attributes.get("auto_pad", b"NOTSET") not in (b"NOTSET", b"VALID"):
            refuse(f"Conv {node.name}: auto_pad; give the padding as numbers")
        (stride,), (gap,), pads = (attributes.get(name, other) for name, other in
                                   (("strides", [1]), ("dilations", [1]), ("pads", [0, 0])))
        if pads[1]:
            refuse(f"Conv {node.name} pads {pads[1]} zeros after the window, but in a stream the next samples come there. Train "
                   "with padding 0, or with zeros only before the window: F.pad(x, (kernel - stride, 0))")
        group, name = attributes.get("group", 1), node.name or f"conv{len(self.convs)}"
        cout, lanes, taps = weight.shape

        def dense(values):
            """Without groups and holes: what they skip is a zero."""
            full = np.zeros((cout, channels, (taps - 1) * gap + 1), dtype=values.dtype)
            for i in range(cout):
                first = i // (cout // group) * lanes
                full[i, first:first + lanes, ::gap] = values[i]
            return full

        bias = self.constant(node.input[2]) if len(node.input) > 2 and node.input[2] else np.zeros(cout)
        self.convs.append(Layer(name, dense(weight.astype(float)), bias.astype(float), stride, pads[0] + self.waiting,
                                steps and (dense(steps[0]), steps[1])))
        self.frames = (length + pads[0] + self.waiting - (taps - 1) * gap - 1) // stride + 1
        self.waiting = 0
        if self.frames < 1:
            refuse(f"Conv {node.name}: the window is shorter than the kernel")
        self.index = np.arange(cout * self.frames).reshape(1, cout, self.frames)

    def on_batchnormalization(self, node, attributes):
        layer = self.layer
        if layer is None or layer.relu or self.gap and not self.dense or attributes.get("training_mode", 0):
            refuse(f"BatchNormalization {node.name}: only right after a layer, exported with model.eval()")
        scale, shift, mean, variance = (self.constant(name).astype(float) for name in node.input[1:5])
        factor = scale / np.sqrt(variance + attributes.get("epsilon", 1e-5))
        layer.weight = layer.weight * factor.reshape(-1, *[1] * (layer.weight.ndim - 1))
        layer.bias, layer.steps = (layer.bias - mean) * factor + shift, None

    def pooled(self, node, kept):
        channels, self.frames = self.channels_first(node)
        self.finished(node)
        if self.dense or self.gap or not self.convs:
            refuse(f"{node.op_type} {node.name}: only between the last Conv1D and the head")
        self.gap, self.index = True, np.arange(channels).reshape(1, channels, *[1] * kept)

    def on_globalaveragepool(self, node, attributes):
        self.pooled(node, True)

    def on_averagepool(self, node, attributes):
        if attributes["kernel_shape"] != [self.index.shape[-1]] or any(attributes.get("pads", [0])):
            refuse(f"AveragePool {node.name}: only over all frames")
        self.pooled(node, True)

    def on_reducemean(self, node, attributes):
        axes = attributes.get("axes") or (self.constant(node.input[1]).tolist() if len(node.input) > 1 else [])
        if [axis % self.index.ndim for axis in axes] != [2]:
            refuse(f"ReduceMean {node.name}: only over all frames")
        self.pooled(node, attributes.get("keepdims", 1))

    def on_gemm(self, node, attributes):
        weight, steps = self.constant(node.input[1]), self.steps.get(node.input[1])
        if attributes.get("alpha", 1) != 1 or attributes.get("beta", 1) != 1 or attributes.get("transA", 0):
            refuse(f"Gemm {node.name}: alpha, beta or transA")
        turn = (lambda values: values) if attributes.get("transB", 0) else np.transpose
        bias = self.constant(node.input[2]) if len(node.input) > 2 and node.input[2] else 0
        self.connect(node, turn(weight), bias, steps and (turn(steps[0]), steps[1]))

    def on_matmul(self, node, attributes):
        steps = self.steps.get(node.input[1])
        self.connect(node, self.constant(node.input[1]).T, 0, steps and (steps[0].T, steps[1]))

    def connect(self, node, weight, bias, steps):
        self.finished(node)
        if not self.convs or len(self.dense) == 2 or weight.ndim != 2 or self.index.shape[-1] != self.index.size:
            refuse(f"{node.op_type} {node.name}: the head has two fully connected layers on one vector")
        order = self.index.ravel()
        if not self.dense and not self.gap:                # the hardware reads the features frame by frame
            channels = self.convs[-1].weight.shape[0]
            order = order % self.frames * channels + order // self.frames
        back = np.argsort(order)
        self.dense.append(Layer(node.name or f"fc{len(self.dense) + 1}", weight[:, back].astype(float),
                                np.broadcast_to(np.ravel(bias), len(weight)).astype(float),
                                steps=steps and (steps[0][:, back], steps[1])))
        self.index = np.arange(len(weight)).reshape(*self.index.shape[:-1], len(weight))
        self.logits = node.output[0]

    def on_add(self, node, attributes):
        layer, value = self.layer, self.constant(node.input[1])
        if layer is None or layer.relu or self.gap and not self.dense:
            refuse(f"Add {node.name}: only as the bias of a layer")
        shape = (1, -1, 1) if not self.dense else (-1,)
        layer.bias = (layer.bias.reshape(shape) + value).reshape(-1)
        if layer.bias.size != len(layer.weight):
            refuse(f"Add {node.name}: one bias for each output")
        if self.dense:
            self.logits = node.output[0]

    def on_softmax(self, node, attributes):
        if len(self.dense) != 2:
            refuse(f"{node.op_type} {node.name}: only after the output layer")

    on_logsoftmax = on_softmax

    def on_argmax(self, node, attributes):
        self.on_softmax(node, attributes)
        self.closed = True


def fitted(net):
    """The same function in a form that the sequencer takes: it reads and writes four bytes at a time."""
    notes, before, convs = list(net.notes), 1, []
    causal = all(layer.pad == layer.weight.shape[2] - layer.stride for layer in net.convs)
    if not causal and any(layer.pad for layer in net.convs):
        refuse("padding " + ", ".join(str(layer.pad) for layer in net.convs) + "; use 0 for every layer or kernel - stride "
               "zeros before the window for every layer")
    if net.convs[0].stride % 4:
        refuse(f"stride {net.convs[0].stride} in the first layer; it must be a multiple of 4, because the sequencer reads "
               "four samples at a time")

    def wider(layer, inputs, outputs, taps=None):
        """Zeros for more inputs, outputs and older taps."""
        def grown(values):
            shape = (outputs, inputs) if taps is None else (outputs, inputs, taps)
            full = np.zeros(shape, dtype=values.dtype)
            full[(slice(values.shape[0]), slice(values.shape[1]), *([slice(taps - values.shape[2], None)] if taps else []))] = values
            return full
        return replace(layer, weight=grown(layer.weight), bias=np.pad(layer.bias, (0, outputs - len(layer.bias))),
                       steps=layer.steps and (grown(layer.steps[0]), layer.steps[1]))

    up = lambda count: count + 3 & ~3  # noqa: E731
    for i, layer in enumerate(net.convs):
        outputs, _, taps = layer.weight.shape
        longer = max(taps, layer.stride) if i else up(max(taps, layer.stride))
        for text, old, new in (("taps", taps, longer), ("channels", outputs, up(outputs))):
            if old != new:
                notes.append(f"{layer.name}: {new - old} {text} of zeros added to {old}; no answer changes")
        convs.append(replace(wider(layer, before, up(outputs), longer), pad=layer.pad + longer - taps))
        before = up(outputs)
    first, last = net.dense
    hidden = len(first.bias)
    if hidden % 4:
        notes.append(f"{first.name}: {-hidden % 4} hidden units of zeros added to {hidden}; no answer changes")
    if net.gap:
        first = wider(first, before, up(hidden))
    else:                                                  # frame by frame: the new channels stand at the end of each frame
        channels = len(net.convs[-1].bias)
        keep = [frame * before + lane for frame in range(net.frames) for lane in range(channels)]

        def spread(values):
            full = np.zeros((hidden, net.frames * before), dtype=values.dtype)
            full[:, keep] = values
            return full
        first = wider(replace(first, weight=spread(first.weight), steps=first.steps and (spread(first.steps[0]), first.steps[1])),
                      net.frames * before, up(hidden))
    left = net.window - net.used
    if left:
        notes.append(f"the network does not use the last {left} samples of its window; the INT8 network answers {left} samples earlier")
    return replace(net, convs=convs, dense=[first, wider(last, up(hidden), len(last.bias))], notes=notes)


# ----- the network on numbers
def windows(values, taps, stride):
    return np.lib.stride_tricks.sliding_window_view(values, taps, axis=2)[:, :, ::stride]


def convolve(values, layer, pad):
    """[windows, inputs, samples] -> [windows, outputs, frames]"""
    parts = windows(np.pad(values, ((0, 0), (0, 0), (pad, 0))), layer.weight.shape[2], layer.stride)
    count, _, frames, _ = parts.shape
    flat = parts.transpose(0, 2, 1, 3).reshape(count * frames, -1)
    return (flat @ layer.weight.reshape(len(layer.weight), -1).T + layer.bias).reshape(count, frames, -1).transpose(0, 2, 1)


def activations(net, values):
    """The floating-point network: the output of every layer with ReLU."""
    values, found = values[:, None, :net.used], []
    for layer in net.convs:
        values = np.clip(convolve(values, layer, layer.pad), 0, layer.cap)
        found.append(values)
    frames = values[:, :, -net.frames:]
    features = frames.mean(axis=2) if net.gap else frames.transpose(0, 2, 1).reshape(len(frames), -1)
    first = net.dense[0]
    return [*found, np.clip(features @ first.weight.T + first.bias, 0, first.cap)]


def integer_logits(model, samples):
    """The INT8 network on windows of int8 samples, each at the end of a new stream (zeros before it)."""
    step = int(np.prod([layer["s"] for layer in model["convs"]]))
    values = np.pad(samples.astype(float), ((0, 0), (-samples.shape[1] % step, 0)))[:, None]

    def rounded(total, layer):
        product = np.maximum(total * layer["M"], 0).astype(np.int64)      # below 2^46: exact in floating point too
        return np.minimum(product + (1 << layer["shift"] - 1) >> layer["shift"], 127).astype(float)

    for layer in model["convs"]:
        weight = np.array(layer["weight"], dtype=float)[:, :, ::-1]
        plain = Layer("", weight, np.array(layer["bias"], dtype=float), layer["s"])
        values = rounded(convolve(values, plain, layer["k"] - layer["s"]), layer)
    count = model["arch"]["window"] // step
    frames = np.pad(values, ((0, 0), (0, 0), (max(0, count - values.shape[2]), 0)))[:, :, -count:]
    gap = model["arch"]["head"] == "gap"
    features = frames.sum(axis=2) if gap else frames.transpose(0, 2, 1).reshape(len(frames), -1)
    first, last = model["fc1"], model["fc2"]
    hidden = rounded(features @ np.array(first["weight"], dtype=float).T + first["bias"], first)
    return (hidden @ np.array(last["weight"], dtype=float).T + last["bias"]).astype(np.int64)


def in_chunks(function, values):
    return np.concatenate([function(values[i:i + CHUNK]) for i in range(0, len(values), CHUNK)])


# ----- rounding
def fraction(ratio, name):
    """M and shift with ratio ~ M / 2^shift, M below 2^15 and as large as possible."""
    if not 0 < ratio < 1 << 14:
        refuse(f"{name}: scale {ratio:g} cannot be written as M / 2^shift")
    shift = min(31, 15 - frexp(ratio)[1])
    multiplier = round(ratio * (1 << shift))
    if multiplier > 32767:
        multiplier, shift = round(ratio * (1 << shift - 1)), shift - 1
    if multiplier < 1:
        refuse(f"{name}: scale {ratio:g} is too small for M / 2^31")
    return multiplier, shift


def equalized(net):
    """Channels of one layer with similar weight ranges: a factor moves through the ReLU into the next layer."""
    convs, first = [replace(layer) for layer in net.convs], replace(net.dense[0])
    for layer, following in zip(convs, [*convs[1:], first]):
        if layer.cap != np.inf:
            continue
        lanes = len(layer.bias)
        after = following.weight.reshape(len(following.weight), -1, lanes) if following is first and not net.gap else (
            following.weight.reshape(len(following.weight), lanes, -1).transpose(0, 2, 1))
        here, there = np.abs(layer.weight).max(axis=(1, 2)), np.abs(after).max(axis=(0, 1))
        factor = np.sqrt(np.divide(there, here, out=np.ones(lanes), where=(here > 0) & (there > 0)))
        layer.weight, layer.bias, layer.steps = layer.weight * factor[:, None, None], layer.bias * factor, None
        after = after / factor
        following.weight = (after if following is first and not net.gap else after.transpose(0, 2, 1)).reshape(following.weight.shape)
        following.steps = None
    return replace(net, convs=convs, dense=[first, net.dense[1]])


def quantized(net, scale, tops, classes):
    """The INT8 network for an input scale and the largest activation of each layer. Returns it with the logit scale."""
    layers, before = [], scale
    for i, (layer, top) in enumerate(zip([*net.convs, *net.dense], [*tops, None])):
        integers, step = layer.steps or (None, float(np.abs(layer.weight).max()) / 127)
        if not step:
            refuse(f"{layer.name}: all weights are zero")
        if integers is None:
            integers = np.rint(layer.weight / step).astype(int)
        total = before * step / (net.frames if net.gap and i == len(net.convs) else 1)     # the hardware adds, not averages
        item = {"bias": np.rint(layer.bias / total).astype(int).tolist()}
        if top is not None:
            before = top / 127
            item["M"], item["shift"] = fraction(total / before, layer.name)
        if i < len(net.convs):
            cout, cin, taps = integers.shape
            item.update(cin=cin, cout=cout, k=taps, s=layer.stride, weight=integers[:, :, ::-1].tolist())
        else:
            item.update(weight=integers.tolist(), fan_in=integers.shape[1])
        layers.append(item)
    *convs, first, last = layers
    first["input"] = "frame_sum" if net.gap else "frames"
    return {"format": FORMAT, "classes": classes, "convs": convs, "fc1": first, "fc2": last,
            "arch": {"window": net.frames * net.stride, "head": "gap" if net.gap else "flat", "hidden": len(first["bias"]),
                     "classes": len(classes), "convs": [{key: c[key] for key in ("cin", "cout", "k", "s")} for c in convs]},
            }, total


def steps_of(values, scale):
    return np.clip(np.rint(values / scale), -128, 127).astype(np.int8)


def compared(model, unit, scale, net, values, logits, labels):
    """How the answers of the INT8 network differ from those of the file."""
    got = in_chunks(lambda part: integer_logits(model, part), steps_of(values[:, :net.used], scale))
    real, best, wanted = got * unit, got.argmax(axis=1), logits.argmax(axis=1)
    apart = np.abs(real - logits)
    result = {"windows": len(values), "same_class": int((best == wanted).sum()),
              "logit_difference": {"mean": float(apart.mean()), "largest": float(apart.max()),
                                   "largest_logit": float(np.abs(logits).max())}}
    if labels is not None:
        result["correct"] = {"file": int((wanted == labels).sum()), "int8": int((best == labels).sum())}
    return result


def answers(model, net, values):
    """The logits of the file itself, from ONNX's reference implementation."""
    from onnx import ModelProto, helper
    copy = ModelProto()
    copy.CopyFrom(model)
    del copy.graph.output[:]
    copy.graph.output.append(helper.make_empty_tensor_value_info(net.logits))
    shape = [dim.dim_value for dim in copy.graph.input[0].type.tensor_type.shape.dim]
    run, name = evaluator(copy).run, copy.graph.input[0].name
    size = 1 if shape[0] == 1 else CHUNK
    found = [run(None, {name: values[i:i + size].astype(np.float32).reshape(-1, *shape[1:])})[0]
             for i in range(0, len(values), size)]
    return np.concatenate([part.reshape(-1, part.shape[-1]) for part in found]).astype(float)


def load(path):
    """Windows and labels (or None) from .npy (windows) or .npz (x and, if known, y)."""
    try:
        loaded = np.load(path, allow_pickle=False)
        return (loaded, None) if isinstance(loaded, np.ndarray) else (loaded["x"], loaded["y"] if "y" in loaded else None)
    except KeyError as error:
        raise ValueError("the .npz file needs an array x with the windows") from error


def checked_data(data, window):
    values, labels = data
    if not len(values) or not np.issubdtype(values.dtype, np.number) or values.size != len(values) * window:
        raise ValueError(f"the data needs windows of {window} samples, got the shape {values.shape}")
    values = values.reshape(len(values), window).astype(float)
    if not np.isfinite(values).all():
        raise ValueError("the data has values that are not numbers")
    if labels is not None and np.shape(labels) != (len(values),):
        raise ValueError("the labels y need one class number for each window")
    return values, labels


def convert(raw, data=None, classes=None):
    """Returns (native INT8 network, report). `data` is (windows, labels or None)."""
    from google.protobuf.message import DecodeError
    import onnx
    if not 0 < len(raw) <= MAX_FILE:
        raise ValueError(f"the ONNX file must have 1 to {MAX_FILE} bytes")
    try:
        model = onnx.load_model_from_string(raw)
    except DecodeError as error:
        raise ValueError("not an ONNX file") from error
    try:
        onnx.checker.check_model(model)
    except onnx.checker.ValidationError as error:
        raise ValueError(f"not a valid ONNX model: {str(error)[:200]}") from error
    net = fitted(Reader(model).network())
    count = len(net.dense[1].bias)
    classes = classes or [str(k) for k in range(count)]
    if len(classes) != count or count < 2:
        raise ValueError(f"the network has {count} outputs; give a name for each (at least two)")
    layers = [*net.convs, net.dense[0]]
    told = net.scale is not None and all(layer.top is not None for layer in layers)
    if data is None and not told:
        raise ValueError("this file has no activation ranges: give example windows with --data")
    values, labels = (None, None) if data is None else checked_data(data, net.window)
    logits = None if data is None else answers(model, net, values)
    if told:
        chosen, scale, tops = net, net.scale, [min(layer.top, layer.cap) for layer in layers]
        result, unit = quantized(net, scale, tops, classes)
        ranges, compare = "from the quantizers in the file", slice(None)
    else:
        # Every second window sets the ranges, the others measure the result.
        learn, compare = slice(0, None, 2), slice(1, None, 2) if len(values) > 1 else slice(None)
        best = None
        scale = net.scale or max(values[learn].max() / 127, -values[learn].min() / 128)
        if not scale:
            raise ValueError("the example windows are all zero")
        for form, text in ((net, ""), (equalized(net), ", weight ranges of the channels equalized")):
            seen = [np.concatenate([part.ravel() for part in level]) for level in
                    zip(*(activations(form, values[learn][i:i + CHUNK]) for i in range(0, len(values[learn]), CHUNK)))]
            for percent in PERCENTILES:
                tops = [min(float(np.percentile(level, percent)), layer.cap) or float(level.max()) or 1.0
                        for level, layer in zip(seen, layers)]
                try:
                    candidate, step = quantized(form, scale, tops, classes)
                    parse(candidate, "")
                except ValueError as error:                # a layer that is almost always zero: its bias has no 32-bit value
                    problem = error
                    continue
                measured = compared(candidate, step, scale, form, values[learn], logits[learn], None)
                key = -measured["same_class"], measured["logit_difference"]["mean"]
                if best is None or key < best[0]:
                    best = key, form, candidate, step, f"from {len(values[learn])} example windows, {percent}th percentile{text}"
        if best is None:
            raise problem
        _, chosen, result, unit, ranges = best
    identity = sha256(json.dumps(result, sort_keys=True).encode()).hexdigest()
    ir = parse(result, identity)                           # the compiler's own limits, the 32-bit accumulators included
    result["source"] = {"onnx_sha256": sha256(raw).hexdigest(), "input_scale": scale, "logit_scale": unit}
    report = {"onnx_sha256": sha256(raw).hexdigest(),
              "input": {"window": net.window, "scale": scale, "rule": "sample = round(x / scale), limited to -128..127"},
              "logit_scale": unit, "stride": net.stride, "frames": net.frames, "head": ir["head"], "classes": classes,
              "layers": [{"name": layer.name, "weights": list(layer.weight.shape),
                          "weights_from": "the integers in the file" if layer.steps else "rounded to 8 bits"}
                         for layer in [*chosen.convs, *chosen.dense]],
              "parameter_bytes": sum(layer.weight.size + 4 * layer.bias.size for layer in [*net.convs, *net.dense]),
              "activation_ranges": ranges, "exact_changes": net.notes,
              "comparison": None if data is None else compared(
                  result, unit, scale, chosen, values[compare], logits[compare], None if labels is None else labels[compare])}
    return result, report
