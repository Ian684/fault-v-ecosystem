"""Fit two compact INT8 classifiers for v1 runtime integration using train partitions."""
import argparse
from datetime import datetime, timezone
from hashlib import sha256
import importlib.util
import json
from pathlib import Path
import subprocess
from uuid import uuid4

import numpy as np

from audit_frozen_requantization import FREEZES
from verify_speech_freeze import match_git_bytes

ROOT = Path(__file__).resolve().parents[2]


def digest(data):
    return sha256(data).hexdigest()


def blob(repo, commit, path):
    return subprocess.check_output(["git", "-C", str(repo), "show", f"{commit}:v2/{path}"], timeout=45)


def features(signal):
    centered = signal - np.mean(signal)
    spectrum = np.abs(np.fft.rfft(centered * np.hanning(len(signal)))) ** 2
    return np.array([np.log1p(band.sum()) for band in np.array_split(spectrum[1:], 8)])


def speech(args, stage):
    commit, manifest = FREEZES["speech"]
    freeze = json.loads(blob(args.hardware, commit, f"models/manifests/{manifest}"))
    dataset = args.data / "speech_commands/extract"
    identities = json.loads(blob(args.hardware, commit, "models/manifests/speech_kws10.json"))
    for name, expected in identities["list_sha256"].items():
        if digest((dataset / f"{name}_list.txt").read_bytes()) != expected:
            raise ValueError("speech lists differ from the frozen split")
    key = "models/speech_pilot/data.py"
    raw = blob(args.hardware, commit, key)
    match_git_bytes(key, raw, freeze["code"][key])
    path = stage / "speech_data.py"
    path.write_bytes(raw)
    spec = importlib.util.spec_from_file_location("runtime_speech_data", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.DATA_DIR = str(dataset)
    names = ["yes", "no"]
    records = {}
    for split, limit in (("train", 32), ("tune", 4)):
        files = module.files(split)
        rows = []
        for label, name in enumerate(names):
            selected = [relative for relative, _ in files if relative.startswith(name + "/")][:limit]
            if len(selected) != limit:
                raise ValueError("speech split has too few input clips")
            for relative in selected:
                raw = (dataset / relative).read_bytes()
                rows.append((label, relative, digest(raw), features(module.load_clip(relative))))
        records[split] = rows
    return names, records, {"commit": commit, "data_loader_sha256": digest(path.read_bytes())}


def bearings(args):
    commit, manifest = FREEZES["paderborn"]
    freeze = json.loads(blob(args.hardware, commit, f"models/manifests/{manifest}"))
    key = "models/manifests/paderborn_pu3.json"
    raw_split = blob(args.hardware, commit, key)
    match_git_bytes(key, raw_split, freeze["code"][key])
    split = json.loads(raw_split)["split"]
    data = args.data / "paderborn"
    labels = {"K0": 0, "KA": 1, "KI": 2}
    records = {}
    caches = {}
    for role, limit in (("train", 8), ("tune", 4)):
        rows = []
        for group in split[role]:
            path = data / "cache16k" / f"{group}.npz"
            caches[group] = digest(path.read_bytes())
            with np.load(path, allow_pickle=False) as saved:
                names = saved["names"]
                if len(names) < limit:
                    raise ValueError("bearing cache is incomplete")
                for index in range(limit):
                    name = str(names[index])
                    if Path(name).name != name or group not in name or not (data / "extract" / group / name).is_file():
                        raise ValueError("bearing cache recording identity differs from the intake")
                    sample = saved[f"s{index}"][:4096]
                    rows.append((labels[group[:2]], f"{group}/{name}", digest(sample.tobytes()), features(sample)))
        records[role] = rows
    return list(labels), records, {"commit": commit, "split_sha256": digest(raw_split), "caches_sha256": caches}


def fit(labels, records):
    training = records["train"]
    features_train = np.asarray([row[3] for row in training])
    center = features_train.mean(axis=0)
    spread = np.maximum(features_train.std(axis=0), 1e-9)

    def quantize(values):
        return np.clip(np.rint((values - center) * 24 / spread), -128, 127).astype(np.int32)

    training_x = quantize(features_train)
    design = np.column_stack((training_x, np.ones(len(training_x))))
    targets = np.eye(len(labels))[[row[0] for row in training]]
    regularization = np.diag([16.0] * 8 + [0.0])
    coefficients = np.linalg.solve(design.T @ design + regularization, design.T @ targets)
    unit = float(np.max(np.abs(coefficients[:-1]))) / 127
    if not np.isfinite(unit) or unit <= 0:
        raise ValueError("training produced a degenerate model")
    weights = np.rint(coefficients[:-1].T / unit).astype(np.int32)
    bias = np.rint(coefficients[-1] / unit).astype(np.int32)
    vectors = []
    for truth, relative, identity, feature in records["tune"]:
        x = quantize(feature)
        logits = weights @ x + bias
        vectors.append({"capture": relative, "sample_sha256": identity, "label": truth,
                        "input": x.tolist(), "logits": logits.tolist(), "class": int(np.argmax(logits))})
    if len({row["class"] for row in vectors}) < 2:
        raise ValueError("runtime vectors need at least two observed predicted classes")
    return {"labels": labels, "weights": weights.tolist(), "bias": bias.tolist(),
            "feature_center": center.tolist(), "feature_std": spread.tolist(), "weight_unit": unit,
            "training": [{"source": row[1], "label": row[0], "sha256": row[2]} for row in training],
            "vectors": vectors}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--hardware", type=Path, required=True)
    cli.add_argument("--data", type=Path, required=True)
    args = cli.parse_args()
    run_id = datetime.now(timezone.utc).strftime("k4-os-model-fit-%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    work = ROOT / "evidence" / run_id
    work.mkdir()
    stage = ROOT / ".tooling" / run_id
    stage.mkdir()
    models = {}
    for name, loader in (("speech", lambda: speech(args, stage)), ("bearing", lambda: bearings(args))):
        labels, records, identity = loader()
        models[name] = {**fit(labels, records), "source": identity}
    artifact = work / "models.json"
    lookup = {"format": "faultos-engineering-linear/1", "features": 8, "models": models}
    artifact.write_text(json.dumps(lookup, indent=2) + "\n", encoding="utf-8", newline="\n")
    receipt = {"run_id": run_id, "exit": 0,
               "scope": "Runtime integration models fitted on train. Tune feature vectors used for independent logit expectations.",
               "models": {name: {"train_records": len(model["training"]), "vectors": len(model["vectors"]),
                                 "classes": len(model["labels"])} for name, model in models.items()},
               "files_sha256": {artifact.name: digest(artifact.read_bytes())}}
    (work / "receipt.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps(receipt, indent=2))


if __name__ == "__main__":
    main()
