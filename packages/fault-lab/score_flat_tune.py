"""Score flat speech exports on tune with an independent dense Conv1D reference."""
import argparse
from datetime import datetime, timezone
import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
from uuid import uuid4

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view
import torch

from data_intake import sha
from run_flat_qat import BASE, FREEZE
from speech_tune_guard import deny_test_audio


def int32_affine(patches, weights, bias):
    weights = np.asarray(weights, dtype=np.int64)
    bias = np.asarray(bias, dtype=np.int64)
    if (np.abs(weights).max() > 127 or
            np.any(np.abs(weights).sum(axis=1) * 128 + np.abs(bias) >= 2**31)):
        raise ValueError("exported affine layer exceeds safe INT32 accumulation")
    return patches @ weights.astype(np.int32).T + bias.astype(np.int32)


def relu_rq(acc, layer):
    multiplier, shift = layer["M"], layer["shift"]
    if not 0 < multiplier <= 32767 or not 0 < shift <= 31:
        raise ValueError("exported requantization outside pinned contract")
    product = acc.astype(np.int64) * multiplier
    # A negative product maps to zero at ReLU, and positive ties round up.
    rounded = (np.maximum(product, 0) + 2 ** (shift - 1)) // 2**shift
    return np.minimum(rounded, 127).astype(np.int32)


def logits(model, samples):
    activation = samples[:, :, None].astype(np.int32)
    step_total = 1
    for layer in model["convs"]:
        width, step = layer["k"], layer["s"]
        padded = np.pad(activation, ((0, 0), (width - step, 0), (0, 0)))
        windows = sliding_window_view(padded, width, axis=1)[:, ::step, :, ::-1]
        patch = np.ascontiguousarray(windows).reshape(*windows.shape[:2], -1)
        weights = np.asarray(layer["weight"]).reshape(layer["cout"], -1)
        activation = relu_rq(int32_affine(patch, weights, layer["bias"]), layer)
        step_total *= step
    frames = model["arch"]["window"] // step_total
    fc1, fc2 = model["fc1"], model["fc2"]
    flat = activation[:, -frames:, :].reshape(samples.shape[0], -1)
    hidden = relu_rq(int32_affine(flat, fc1["weight"], fc1["bias"]), fc1)
    return int32_affine(hidden, fc2["weight"], fc2["bias"])


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def metrics(truth, prediction, classes):
    matrix = np.zeros((classes, classes), dtype=int)
    np.add.at(matrix, (truth, prediction), 1)
    denominators = matrix.sum(0) + matrix.sum(1)
    score = np.divide(2 * matrix.diagonal(), denominators,
                      out=np.zeros(classes), where=denominators != 0)
    return {"accuracy": float(np.trace(matrix) / len(truth)), "macro_f1": float(score.mean()),
            "confusion_matrix": matrix.tolist()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("hardware", type=Path)
    parser.add_argument("dataset", type=Path)
    parser.add_argument("training_receipt", type=Path)
    parser.add_argument("--baseline-only", action="store_true")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[2]
    stage = root / ".tooling" / args.training_receipt.parent.name
    data = args.dataset.resolve()
    torch.set_num_threads(4)
    identity_source = subprocess.check_output(
        ["git", "-C", str(args.hardware), "show", f"{FREEZE}:v2/models/manifests/speech_kws10.json"])
    identity = json.loads(identity_source)
    for split, expected in identity["list_sha256"].items():
        contents = (data / f"{split}_list.txt").read_bytes()
        if hashlib.sha256(contents).hexdigest() != expected:
            raise ValueError(f"{split} paths differ from the frozen dataset")
    denied = deny_test_audio(data)
    sd = load("pinned_speech_data", stage / "v2/models/speech_pilot/data.py")
    trainer_path = stage / "v2/models/cwru_pilot/train.py"
    sys.path.insert(0, str(trainer_path.parent))
    train = load("pinned_speech_trainer", trainer_path)
    upstream_path = stage / "pinned_stream_sim.py"
    stream_source = subprocess.check_output(
        ["git", "-C", str(args.hardware), "show", f"{FREEZE}:v2/runtime/stream_sim.py"])
    upstream_path.write_bytes(stream_source)
    upstream = load("pinned_stream_reference", upstream_path)
    records = sd.recordings("tune")
    truth = np.array([record["label"] for record in records])
    if (len(truth), len({record["group"] for record in records})) != (
            identity["clips"]["tune"], identity["speakers"]["tune"]):
        raise ValueError("tune cohort differs from the audited freeze")
    paths = {"frozen": stage / f"{BASE}.json"}
    training_sha = None
    if not args.baseline_only:
        training = json.loads(args.training_receipt.read_bytes())
        if training["exit"]:
            raise ValueError("QAT training failed")
        training_sha = sha(args.training_receipt)
        candidate = args.training_receipt.parent / "flat_qat_s1.json"
        for path in (candidate, candidate.with_name("flat_qat_s1_fp32.pt")):
            if sha(path) != training["files_sha256"][path.name]:
                raise ValueError(f"training artifact changed: {path.name}")
        paths["candidate"] = candidate
    results = {}
    for label, path in paths.items():
        model = json.loads(path.read_bytes())
        arch = model["arch"]
        if arch["head"] != "flat" or arch["arch_preset"] != "speech_c":
            raise ValueError("this experiment requires speech_c flat")
        train.ARCH.update(arch)
        weights = path.with_name(f"{path.stem}_fp32.pt")
        net = train.Net()
        net.load_state_dict(torch.load(weights, weights_only=True))
        net.eval()
        scale = model["input_scale"]
        clip_arrays = np.stack([sd.quantize_signal(record["signal"], scale).astype(np.int8)
                                for record in records])
        stride = int(np.prod([layer["s"] for layer in model["convs"]]))
        for class_id in np.unique(truth):
            clip = clip_arrays[np.flatnonzero(truth == class_id)[0]]
            engine = upstream.StreamEngine(model, stride)
            engine.push(clip)
            frames, _ = engine.frames_for_window(len(clip) // stride * stride - 1)
            _, expected, _ = upstream.CertifiedHead(model).full(frames)
            if not np.array_equal(logits(model, clip[None, :])[0], expected):
                raise ValueError(f"{label}: independent logits differ for tune class {class_id}")
        int8, fp32 = [], []
        with torch.no_grad():
            for start in range(0, len(records), 32):
                batch = clip_arrays[start:start + 32]
                int8.extend(logits(model, batch).argmax(axis=1))
                fp32.extend(net(torch.tensor(batch.astype(np.float32) * scale)[:, None, :])[0].argmax(1).numpy())
        result = {"model_sha256": sha(path), "weights_sha256": sha(weights),
                  "upstream_logit_spot_checks": len(np.unique(truth)),
                  "int8": metrics(truth, int8, len(model["classes"])),
                  "fp32": metrics(truth, fp32, len(model["classes"]))}
        results[label] = result
        print(json.dumps({"model": label, "int8": result["int8"]["accuracy"],
                          "fp32": result["fp32"]["accuracy"]}), flush=True)
    stamp = datetime.now(timezone.utc).strftime("k2-flat-tune-%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    out = root / "evidence" / stamp
    out.mkdir()
    report = {"run_id": stamp, "exit": 0, "scope": "Exploratory tune; test WAV access denied.",
              "freeze_commit": FREEZE, "guarded_paths": denied, "tune_clips": len(records),
              "split_manifest_sha256": hashlib.sha256(identity_source).hexdigest(),
              "training_receipt_sha256": training_sha, "references_sha256": sha(upstream_path),
              "score_code_sha256": sha(Path(__file__)), "models": results}
    (out / "receipt.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(stamp, flush=True)


if __name__ == "__main__":
    main()
