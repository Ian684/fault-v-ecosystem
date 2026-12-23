"""Random networks from PyTorch through `fv cc import` (packages/fault-cc/trained_onnx.py).

Each network is exported to ONNX by PyTorch and quantized by ONNX Runtime in several ways. For every file:
  file    what the importer takes for the file's answers equals ONNX Runtime
  exact   with the steps that round left out, the network that was read gives the same logits as PyTorch
  int8    the arrays that measure the INT8 network equal fault-nn/stream_v2.py, which is written from the numeric contract

Needs torch, onnxruntime and onnx: ../Fault_V2_Diamond/venv/Scripts/python.exe -B tests/fuzz_trained_onnx.py [--seed N]
        [--onnx .tooling/fault-cc-env/Lib/site-packages]
"""
import argparse
from collections import Counter
from pathlib import Path
import random
import sys
from tempfile import TemporaryDirectory
import time
import warnings

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), *(str(ROOT / "packages" / name) for name in ("fault-cc", "fault-nn"))]


def network(rng, torch):
    """A random network that the hardware can run, and its window."""
    nn = torch.nn
    count, causal = rng.randint(1, 4), rng.random() < 0.4
    layers, channels, strides, taps = [], 1, [], []
    for i in range(count):
        stride = rng.choice((4, 8)) if i == 0 else rng.choice((1, 2, 3, 4))
        kernel = rng.randint(stride if causal or i else 1, 12)
        hole = rng.choice((1, 1, 1, 2)) if not causal else 1
        group = channels if i and rng.random() < 0.25 else 1
        outputs = channels * rng.choice((1, 2)) if group > 1 else rng.choice((4, 6, 8, 12))
        if causal:
            layers.append(nn.ConstantPad1d((kernel - stride, 0), 0.0))
        layers.append(nn.Conv1d(channels, outputs, kernel, stride=stride, dilation=hole, groups=group, bias=rng.random() < 0.8))
        if rng.random() < 0.4:
            layers.append(nn.BatchNorm1d(outputs))
            with torch.no_grad():
                layers[-1].running_mean.uniform_(-0.3, 0.3)
                layers[-1].running_var.uniform_(0.2, 2)
                layers[-1].weight.uniform_(0.5, 1.5)
        layers.append(nn.ReLU6() if rng.random() < 0.15 else nn.ReLU())
        channels = outputs
        strides.append(stride)
        taps.append((kernel - 1) * hole + 1)
    frames = rng.randint(2, 6)
    if causal:
        window = frames
        for stride in strides:
            window *= stride
    else:
        window = frames
        for stride, reach in zip(reversed(strides), reversed(taps)):
            window = (window - 1) * stride + reach
        window += rng.randint(0, 3)
    gap, hidden, classes = rng.random() < 0.5, rng.choice((4, 6, 8, 16)), rng.randint(2, 6)

    class Net(nn.Module):
        def __init__(self):
            super().__init__()
            self.convs = nn.Sequential(*layers)
            self.first = nn.Linear(channels if gap else channels * frames, hidden)
            self.last = nn.Linear(hidden, classes)
            self.swap, self.view = rng.random() < 0.5, rng.random() < 0.5

        def forward(self, x):
            x = self.convs(x)
            if gap:
                x = x.mean(dim=2) if self.swap else nn.functional.adaptive_avg_pool1d(x, 1).flatten(1)
            else:
                x = x.transpose(1, 2) if self.swap else x
                x = x.reshape(x.shape[0], -1) if self.view else x.flatten(1)
            return self.last(torch.relu(self.first(x)))

    return Net().eval(), window


def main():
    cli = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    cli.add_argument("--seed", type=int, default=0)
    cli.add_argument("--networks", type=int, default=60)
    cli.add_argument("--onnx", type=Path, default=ROOT / ".tooling/fault-cc-env/Lib/site-packages")
    args = cli.parse_args()
    sys.path.append(str(args.onnx))
    warnings.filterwarnings("ignore")
    import logging
    logging.disable(logging.WARNING)
    import numpy as np
    import onnx
    import onnxruntime
    from onnxruntime.quantization import CalibrationDataReader, QuantFormat, QuantType, quantize_static
    import torch
    import native
    import stream_v2
    import trained_onnx

    class Windows(CalibrationDataReader):
        def __init__(self, values):
            self.rest = iter([{"x": value[None, None].astype(np.float32)} for value in values])

        def get_next(self):
            return next(self.rest, None)

    def runtime(raw, values):
        session = onnxruntime.InferenceSession(raw, providers=["CPUExecutionProvider"])
        return np.concatenate([session.run(None, {"x": value[None, None].astype(np.float32)})[0] for value in values])

    kinds = {"int8 symmetric": dict(activation_type=QuantType.QInt8, extra_options={"ActivationSymmetric": True}),
             "uint8": dict(activation_type=QuantType.QUInt8),
             "int8 per channel": dict(activation_type=QuantType.QInt8, per_channel=True)}
    start, tally, worst, agreed, total, taken = time.perf_counter(), Counter(), {}, Counter(), Counter(), 0
    silent = 0
    for number in range(args.networks):
        rng = random.Random(f"{args.seed}/{number}")
        torch.manual_seed(rng.randrange(1 << 30))
        net, window = network(rng, torch)
        values = np.random.default_rng(rng.randrange(1 << 30)).normal(0, 1, (24, window)) * rng.choice((0.01, 1, 30))
        with TemporaryDirectory(prefix="trained-") as temp:
            plain = Path(temp) / "plain.onnx"
            torch.onnx.export(net, (torch.zeros(1, 1, window),), str(plain), dynamo=False, opset_version=rng.choice((13, 17, 18, 20)), input_names=["x"],
                              dynamic_axes={"x": {0: "n"}} if rng.random() < 0.5 else None)
            files = {"float": plain.read_bytes()}
            kind = list(kinds)[number % 3]
            quantize_static(str(plain), str(Path(temp) / "q.onnx"), Windows(values), quant_format=QuantFormat.QDQ,
                            weight_type=QuantType.QInt8, **kinds[kind])
            files[kind] = (Path(temp) / "q.onnx").read_bytes()
        whole = trained_onnx.fitted(trained_onnx.Reader(onnx.load_model_from_string(files["float"])).network())
        if not all(level.any() for level in trained_onnx.activations(whole, values)):
            silent += 1                                    # ONNX Runtime removes the ReLU of a layer that was always zero
            del files[kind]
        for kind, raw in files.items():
            name = f"network {number}, {kind}"
            model, report = trained_onnx.convert(raw, (values, None))
            read = trained_onnx.fitted(trained_onnx.Reader(onnx.load_model_from_string(raw)).network())
            expected = runtime(raw, values)
            size = np.abs(expected).max()
            found = trained_onnx.answers(onnx.load_model_from_string(raw), read, values)
            # Two implementations may round a quantizer's input at .5 differently, so quantized files get one step of room.
            room = 1e-4 if kind == "float" else 0.1
            assert np.abs(found - expected).max() <= room * size, (name, "file", np.abs(found - expected).max(), size)
            if kind == "float":
                last = trained_onnx.activations(read, values)[-1]
                exact = last @ read.dense[1].weight.T + read.dense[1].bias
                assert np.abs(exact - expected).max() <= 1e-4 * size, (name, "exact", np.abs(exact - expected).max(), size)
            ir = native.parse(model, "0" * 64)
            samples = trained_onnx.steps_of(values[:3, :read.used], report["input"]["scale"])
            measured = trained_onnx.integer_logits(model, samples)
            length = -(-read.used // read.stride) * read.stride
            for window_samples, got in zip(samples, measured):
                stream = [0] * (length - read.used) + window_samples.tolist()
                logits, _, _ = stream_v2.stream(ir, stream, length)[0]
                assert logits == got.tolist(), (name, "int8")
            tally[kind] += 1
            total[kind] += report["comparison"]["windows"]
            agreed[kind] += report["comparison"]["same_class"]
            relative = report["comparison"]["logit_difference"]["mean"] / report["comparison"]["logit_difference"]["largest_logit"]
            worst[kind] = max(worst.get(kind, 0), relative)
            taken += sum(item["weights_from"] == "the integers in the file" for item in report["layers"])
    for kind in tally:
        print(f"{kind}: {tally[kind]} networks, same class {agreed[kind]}/{total[kind]}, "
              f"largest mean logit difference {100 * worst[kind]:.2f} % of the largest logit")
    print(f"networks with a layer that is always zero, only checked in floating point: {silent}")
    print(f"weights taken unchanged from the file: {taken} layers; {time.perf_counter() - start:.0f} s")


if __name__ == "__main__":
    main()
