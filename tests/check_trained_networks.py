"""Networks that were trained on real recordings, from PyTorch through `fv cc import`.

Takes the floating-point weights that the hardware project trained (bearings from CWRU and Paderborn, speech commands), exports them
to ONNX with PyTorch and imports them twice: as floating point, and quantized by ONNX Runtime. Measures the classes on
windows of the tune split; half of them set the ranges, the other half is measured. The test splits stay closed.

Needs torch, onnxruntime, scipy and the data sets; run it with the Python of the hardware project:
  ../Fault_V2_Diamond/venv/Scripts/python.exe -B tests/check_trained_networks.py [--output receipt.json]
"""
import argparse
import importlib.util
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import warnings

ROOT = Path(__file__).resolve().parents[1]
NETWORKS = {"cwru, 10 classes": ("cwru_pilot", "cwru_pilot/fault9"),
            "paderborn, all frames": ("paderborn", "paderborn/pu3/model_flat_s1"),
            "paderborn, mean of the frames": ("paderborn", "paderborn/pu3/model_gap_s1"),
            "speech commands": ("speech_pilot", "speech_pilot/kws10_c")}


def main():
    cli = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    cli.add_argument("--hardware", type=Path, default=ROOT.parent / "Fault_V2_Diamond/fault-v")
    cli.add_argument("--onnx", type=Path, default=ROOT / ".tooling/fault-cc-env/Lib/site-packages")
    cli.add_argument("--windows", type=int, default=600)
    cli.add_argument("--output", type=Path)
    args = cli.parse_args()
    sys.path[:0] = [str(ROOT), str(ROOT / "packages/fault-cc")]
    sys.path.append(str(args.onnx))
    warnings.filterwarnings("ignore")
    import logging
    logging.disable(logging.WARNING)
    import numpy as np
    from onnxruntime.quantization import CalibrationDataReader, QuantFormat, QuantType, quantize_static
    import torch
    from torch import nn
    import trained_onnx

    class Windows(CalibrationDataReader):
        def __init__(self, values):
            self.rest = iter([{"x": value[None, None].astype(np.float32)} for value in values])

        def get_next(self):
            return next(self.rest, None)

    class Net(nn.Module):
        def __init__(self, arch, state):
            super().__init__()
            self.convs = nn.ModuleList(nn.Conv1d(c["cin"], c["cout"], c["k"], stride=c["s"]) for c in arch["convs"])
            self.fc1 = nn.Linear(state["fc1.weight"].shape[1], arch["hidden"])
            self.fc2 = nn.Linear(arch["hidden"], arch["classes"])
            self.gap = arch["head"] == "gap"
            self.load_state_dict(state)

        def forward(self, x):
            for conv in self.convs:
                x = torch.relu(conv(nn.functional.pad(x, (conv.kernel_size[0] - conv.stride[0], 0))))
            x = x.mean(dim=2) if self.gap else x.permute(0, 2, 1).flatten(1)
            return self.fc2(torch.relu(self.fc1(x)))

    models, rows = args.hardware / "v2/models", []
    for name, (folder, path) in NETWORKS.items():
        spec = importlib.util.spec_from_file_location(folder + "_data", models / folder / "data.py")
        data = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(data)
        found = sorted((models / path).glob("*_fp32.pt")) if (models / path).is_dir() else [models / f"{path}_fp32.pt"]
        weights = found[0]
        frozen = json.loads(weights.with_name(weights.name.replace("_fp32.pt", ".json")).read_text(encoding="utf-8"))
        arch = frozen["arch"]
        window, rng = arch["window"], np.random.default_rng(0)
        if folder == "speech_pilot":
            files = data.files("tune")
            picked = [files[i] for i in rng.permutation(len(files))[:args.windows]]
            x, y = np.stack([data.load_clip(file) for file, _ in picked]), np.array([label for _, label in picked])
        else:
            items = [(record["signal"][at:at + window], record["label"]) for record in data.recordings("tune", arch["classset"])
                     for at in range(0, len(record["signal"]) - window + 1, window)]
            picked = [items[i] for i in rng.permutation(len(items))[:args.windows]]
            x, y = np.stack([signal for signal, _ in picked]), np.array([label for _, label in picked])
        net = Net(arch, torch.load(weights, weights_only=True)).eval()
        with TemporaryDirectory(prefix="trained-") as temp:
            plain, steps = Path(temp) / "plain.onnx", Path(temp) / "steps.onnx"
            torch.onnx.export(net, (torch.zeros(1, 1, window),), str(plain), dynamo=False, input_names=["x"])
            quantize_static(str(plain), str(steps), Windows(x[::2][:100]), quant_format=QuantFormat.QDQ,
                            weight_type=QuantType.QInt8, activation_type=QuantType.QInt8,
                            extra_options={"ActivationSymmetric": True})
            files = {"floating point": plain.read_bytes(), "QDQ": steps.read_bytes()}
        for kind, raw in files.items():
            _, report = trained_onnx.convert(raw, (x, y), frozen["classes"])
            result = report["comparison"]
            rows.append({"network": name, "weights": weights.relative_to(args.hardware).as_posix(), "file": kind,
                         "ranges": report["activation_ranges"], **result})
            print(f"{name}, {kind}: same class {result['same_class']}/{result['windows']}, correct {result['correct']['file']} -> "
                  f"{result['correct']['int8']}, {report['activation_ranges']}")
    if args.output:
        args.output.write_text(json.dumps({"split": "tune", "networks": rows}, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
