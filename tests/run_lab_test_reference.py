"""Independently rerun the four frozen models over both sealed test splits and reconcile the published results.

The integer and float paths come from packages/fault-lab/int8_reference.py. The hardware project's data
loaders are pinned and hash-checked because they define the inputs; its stream engine is not used.
The frozen reference oracle is only used to cross-check a few windows.
"""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import subprocess
import sys
from uuid import uuid4

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "packages/fault-lab"))
from int8_reference import (confusion, float_forward, float_head, geometry, integer_head,  # noqa: E402
                            integer_layers, macro_f1, windows_at)
from verify_speech_freeze import match_git_bytes, verify_split  # noqa: E402
import hashlib  # noqa: E402
import importlib.util  # noqa: E402

DOMAINS = {
    "speech": {"freeze": "120ffe9a58783030d113740dbda75b5306bb59be", "manifest": "models/manifests/freeze_g1.json",
               "results": "f068da47ac4d5234712d991ff3c9c0fd2f333811", "result_dir": "evidence/g1/test_once",
               "loader": "models/speech_pilot/data.py", "dataset": "speech_commands"},
    "paderborn": {"freeze": "5d4b26121a855261ff5aa2558f02530b460fa3eb", "manifest": "models/manifests/freeze_g1_pu.json",
                  "results": "a5a1389176c8ba2402818367bb145bbff8b52a60", "result_dir": "evidence/g1/test_once_pu",
                  "loader": "models/paderborn/data.py", "dataset": "paderborn"},
}
SEED, DRAWS, HOP_PU, HIST = 20261203, 2000, 512, 128
EXTRACT = """import sys, numpy as np, torch
state = torch.load(sys.argv[1], map_location="cpu", weights_only=True)
np.savez(sys.argv[2], **{k: v.detach().numpy() for k, v in state.items()})
"""


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def git(repo, commit, path):
    return subprocess.check_output(["git", "-C", str(repo), "show", f"{commit}:v2/{path}"])


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def bootstrap(correct, groups, rng):
    names = sorted(set(groups))
    index = {g: np.where(np.asarray(groups) == g)[0] for g in names}
    draws = [float(np.mean(correct[np.concatenate([index[names[j]] for j in rng.choice(len(names), len(names))])]))
             for _ in range(DRAWS)]
    return [float(np.percentile(draws, 2.5)), float(np.percentile(draws, 97.5))]


def close(a, b):
    return abs(a - b) <= 1e-12


def pin(args, local, domain, spec):
    manifest_raw = git(args.hardware, spec["freeze"], spec["manifest"])
    manifest = json.loads(manifest_raw)
    pinned = {"manifest": {"path": spec["manifest"], "sha256": sha(manifest_raw)}}
    for path in (spec["loader"], "reference/oracle.py"):
        raw = git(args.hardware, spec["freeze"], path)
        pinned[path] = match_git_bytes(path, raw, manifest["code"][path])
        (local / f"{domain}-{Path(path).name}").write_bytes(raw)
    models = {}
    for key, item in manifest["models"].items():
        model_raw = git(args.hardware, spec["freeze"], item["model"])
        weight_raw = git(args.hardware, spec["freeze"], item["fp32"])
        if sha(model_raw) != item["model_sha256"] or sha(weight_raw) != item["fp32_sha256"]:
            raise ValueError(f"{key}: frozen model or FP32 weights differ")
        result_raw = git(args.hardware, spec["results"], f"{spec['result_dir']}/{key}.json")
        result = json.loads(result_raw)
        if result.get("model_sha256", item["model_sha256"]) != item["model_sha256"] or result.get("model", item["model"]) != item["model"]:
            raise ValueError(f"{key}: published result names a different model")
        if result["freeze_manifest_sha256"] not in (sha(manifest_raw), sha(manifest_raw.replace(b"\n", b"\r\n"))):
            raise ValueError(f"{key}: published result was computed under another freeze manifest")
        pt = local / f"{key}_fp32.pt"
        pt.write_bytes(weight_raw)
        npz = local / f"{key}_fp32.npz"
        subprocess.run([str(args.torch_python), "-I", "-c", EXTRACT, str(pt), str(npz)], check=True)
        with np.load(npz, allow_pickle=False) as saved:
            state = {name: saved[name] for name in saved.files}
        models[key] = {"model": json.loads(model_raw), "state": state, "result": result,
                       "identity": {"model_sha256": item["model_sha256"], "fp32_sha256": item["fp32_sha256"],
                                    "published_result_sha256": sha(result_raw), "head": item["head"],
                                    "fp32_arrays_sha256": sha(npz.read_bytes())}}
    return manifest, pinned, models


def oracle_check(oracle_module, model, stream, ends, reference_logits):
    checked = []
    oracle = oracle_module.Oracle(model)
    for end, logits in zip(ends, reference_logits):
        out = oracle.window(np.asarray(stream, dtype=np.int64), int(end))
        if out["logits"] != [int(v) for v in logits]:
            raise ValueError("vectorized reference differs from the frozen oracle")
        checked.append({"window_end": int(end), "logits": out["logits"], "class": out["cls"]})
    return checked


def speech(args, local, spec, out):
    manifest, pinned, models = pin(args, local, "speech", spec)
    dataset = args.data / spec["dataset"]
    split = verify_split(dataset, json.loads(git(args.hardware, spec["freeze"], "models/manifests/speech_kws10.json")))
    loader = load_module("lab_speech_data", local / "speech-data.py")
    loader.DATA_DIR = str(dataset / "extract")
    oracle_module = load_module("lab_speech_oracle", local / "speech-oracle.py")
    os.environ["FAULTV2_UNSEAL_TEST"] = "1"
    records = loader.recordings("test")
    labels = np.array([r["label"] for r in records])
    groups = [r["group"] for r in records]
    rng = np.random.default_rng(SEED)  # the published evaluation draws both models from one generator
    results = {}
    for key, item in models.items():
        model, state, published = item["model"], item["state"], item["result"]
        stride, frames_per_window = geometry(model)
        scale = model["input_scale"]
        streams = np.stack([loader.quantize_signal(r["signal"], scale) for r in records])
        end = (streams.shape[1] // stride) * stride - 1
        predictions, logits_all, fp32 = [], [], []
        for start in range(0, len(streams), 256):
            batch = streams[start:start + 256]
            frames = integer_layers(model, batch)
            logits, cls, _ = integer_head(model, windows_at(model, frames, [end])[0])
            predictions.append(cls)
            logits_all.append(logits)
            float_frames = float_forward(state, model["convs"], (batch * scale).astype(np.float32))
            fp32.append(float_head(state, float_frames, frames_per_window, item["identity"]["head"]).argmax(axis=1))
        q, logits_all, f = np.concatenate(predictions), np.concatenate(logits_all), np.concatenate(fp32)
        matrix = confusion(labels, q, len(loader.CLASSES))
        picks = sorted({0, len(records) // 3, 2 * len(records) // 3, len(records) - 1})
        oracle = []
        for i in picks:
            oracle += [dict(clip=records[i]["file"], **row) for row in
                       oracle_check(oracle_module, model, streams[i], [end], [logits_all[i]])]
        row = {"clips": int(len(labels)), "speakers": len(set(groups)), "int8_correct": int((q == labels).sum()),
               "int8_acc": float(np.mean(q == labels)), "int8_macro_f1": macro_f1(matrix),
               "fp32_correct": int((f == labels).sum()), "fp32_acc": float(np.mean(f == labels)),
               "confusion_matrix": matrix.tolist(), "int8_acc_ci95_speaker_bootstrap": bootstrap(q == labels, groups, rng),
               "oracle_windows": oracle, "predictions_sha256": sha(q.astype(np.int8).tobytes()),
               "logits_sha256": sha(logits_all.astype("<i4").tobytes())}
        row["published"] = compare_published(row, published, "int8_acc_ci95_speaker_bootstrap")
        if key == "kws10_primary_flat":
            row["negative_controls"] = negative_controls(model, streams, end, labels, len(loader.CLASSES), published)
        np.save(out / f"{key}-predictions.npy", q.astype(np.int8))
        results[key] = dict(identity=item["identity"], **row)
    return {"pinned": pinned, "split": split, "models": results}


def paderborn(args, local, spec, out):
    manifest, pinned, models = pin(args, local, "paderborn", spec)
    loader = load_module("lab_pu_data", local / "paderborn-data.py")
    loader.DATA_DIR = str(args.data / spec["dataset"] / "extract")
    loader.CACHE = str(args.data / spec["dataset"] / "cache16k")
    oracle_module = load_module("lab_pu_oracle", local / "paderborn-oracle.py")
    split_raw = git(args.hardware, spec["freeze"], "models/manifests/paderborn_pu3.json")
    pinned["models/manifests/paderborn_pu3.json"] = match_git_bytes(
        "models/manifests/paderborn_pu3.json", split_raw, manifest["code"]["models/manifests/paderborn_pu3.json"])
    registered = json.loads(split_raw)["split"]
    bearings = {name: set(values) for name, values in loader.SPLIT.items()}
    overlap = {f"{a}-{b}": sorted(bearings[a] & bearings[b]) for a, b in (("train", "tune"), ("train", "test"), ("tune", "test"))}
    if {k: sorted(v) for k, v in bearings.items()} != {k: sorted(v) for k, v in registered.items()} or any(overlap.values()):
        raise ValueError("Paderborn loader split differs from the registered split or bearings overlap")
    os.environ["FAULTV2_UNSEAL_TEST"] = "1"
    records = loader.recordings("test")
    raw_checks = 0
    for record in records:  # the cache must equal a fresh decode of the original .mat file
        fresh = loader.load_file(os.path.join(loader.DATA_DIR, record["group"], record["file"]))
        if not np.array_equal(fresh, record["signal"]):
            raise ValueError(f"cached recording differs from the original file: {record['file']}")
        raw_checks += 1
    results = {}
    for key, item in models.items():
        model, state, published = item["model"], item["state"], item["result"]
        stride, frames_per_window = geometry(model)
        window, scale = model["arch"]["window"], model["input_scale"]
        labels, groups, q, f, logits_all, oracle = [], [], [], [], [], []
        for index, record in enumerate(records):
            x = loader.quantize_signal(record["signal"], scale)
            ends = list(range(window - 1 + HOP_PU, len(x), HOP_PU))
            frames = integer_layers(model, x[None, :])[0]
            picked = np.stack(windows_at(model, frames, ends))
            logits, cls, _ = integer_head(model, picked)
            segments = (np.stack([x[t + 1 - window - HIST:t + 1] for t in ends]) * scale).astype(np.float32)
            float_frames = float_forward(state, model["convs"], segments)
            f.append(float_head(state, float_frames, frames_per_window, item["identity"]["head"]).argmax(axis=1))
            q.append(cls)
            logits_all.append(logits)
            labels += [record["label"]] * len(ends)
            groups += [record["group"]] * len(ends)
            if index % 160 == 0:
                oracle += [dict(recording=record["file"], **row) for row in
                           oracle_check(oracle_module, model, x, [ends[0], ends[-1]], [logits[0], logits[-1]])]
        labels, q, f, logits_all = np.array(labels), np.concatenate(q), np.concatenate(f), np.concatenate(logits_all)
        matrix = confusion(labels, q, len(loader.CLASSES))
        correct = q == labels
        row = {"windows": int(len(labels)), "groups": sorted(set(groups)), "int8_correct": int(correct.sum()),
               "int8_acc": float(np.mean(correct)), "int8_macro_f1": macro_f1(matrix),
               "fp32_correct": int((f == labels).sum()), "fp32_acc": float(np.mean(f == labels)),
               "confusion_matrix": matrix.tolist(),
               "per_group_int8_acc": {g: float(np.mean(correct[np.array(groups) == g])) for g in sorted(set(groups))},
               "int8_acc_ci95_bearing_bootstrap": bootstrap(correct, groups, np.random.default_rng(SEED)),
               "oracle_windows": oracle, "predictions_sha256": sha(q.astype(np.int8).tobytes()),
               "logits_sha256": sha(logits_all.astype("<i4").tobytes())}
        row["published"] = compare_published(row, published, "int8_acc_ci95_bearing_bootstrap")
        np.save(out / f"{key}-predictions.npy", q.astype(np.int8))
        results[key] = dict(identity=item["identity"], **row)
    return {"pinned": pinned, "split": {"registered": registered, "bearing_overlap": overlap,
                                        "recordings": len(records), "fresh_mat_decodes_equal_cache": raw_checks},
            "models": results}


def negative_controls(model, streams, end, labels, classes, published):
    """Deliberately wrong models must not reproduce the published confusion matrix."""
    def run(bad):
        predictions = []
        for start in range(0, len(streams), 256):
            frames = integer_layers(bad, streams[start:start + 256])
            predictions.append(integer_head(bad, windows_at(bad, frames, [end])[0])[1])
        return confusion(labels, np.concatenate(predictions), classes)
    reversed_taps = json.loads(json.dumps(model))
    for layer in reversed_taps["convs"]:
        layer["weight"] = [[lane[::-1] for lane in filt] for filt in layer["weight"]]
    shifted = json.loads(json.dumps(model))
    shifted["convs"][0]["shift"] += 1
    outcome = {}
    for name, bad in (("taps_not_reversed", reversed_taps), ("layer1_shift_plus_one", shifted)):
        matrix = run(bad)
        if matrix.tolist() == published["confusion_matrix"]:
            raise ValueError(f"negative control {name} reproduced the published matrix")
        outcome[name] = {"rejected": True, "int8_correct": int(np.trace(matrix)),
                         "cells_differing": int((matrix != np.array(published["confusion_matrix"])).sum())}
    return outcome


def compare_published(row, published, ci_key):
    checks = {"confusion_matrix": row["confusion_matrix"] == published["confusion_matrix"],
              "int8_acc": close(row["int8_acc"], published["int8_acc"]),
              "int8_macro_f1": close(row["int8_macro_f1"], published["int8_macro_f1"]),
              "fp32_acc": close(row["fp32_acc"], published["fp32_acc"]),
              ci_key: all(close(a, b) for a, b in zip(row[ci_key], published[ci_key]))}
    for key in ("clips", "speakers", "windows", "groups"):
        if key in published:
            checks[key] = row[key] == published[key]
    if "per_group_int8_acc" in published:
        checks["per_group_int8_acc"] = all(close(row["per_group_int8_acc"][g], v) for g, v in published["per_group_int8_acc"].items())
    total = row.get("clips", row.get("windows"))
    checks["fp32_correct_vs_published"] = {"ours": row["fp32_correct"], "published": round(published["fp32_acc"] * total)}
    return checks


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--hardware", type=Path, required=True)
    cli.add_argument("--data", type=Path, required=True)
    cli.add_argument("--torch-python", type=Path, required=True, help="interpreter used only to deserialize FP32 weights")
    args = cli.parse_args()
    run_id = datetime.now(timezone.utc).strftime("k2-lab-test-reference-%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    out, local = ROOT / "evidence" / run_id, ROOT / ".tooling" / run_id
    out.mkdir()
    local.mkdir()
    receipt = {"run_id": run_id, "exit": 1, "evidence_level": "HOST",
               "scope": ("Audit-only rerun of the sealed test splits with an independent vectorized INT8 and FP32 "
                         "reference. No model, threshold or freeze decision depends on it."),
               "numpy": np.__version__}
    try:
        import scipy
        receipt["scipy"] = scipy.__version__
        receipt["speech"] = speech(args, local, DOMAINS["speech"], out)
        receipt["paderborn"] = paderborn(args, local, DOMAINS["paderborn"], out)
        failed = [f"{domain}/{key}/{name}" for domain in ("speech", "paderborn")
                  for key, row in receipt[domain]["models"].items()
                  for name, ok in row["published"].items() if ok is False]
        receipt["mismatches"] = failed
        receipt["exit"] = 0 if not failed else 2
    except (KeyError, OSError, ValueError, OverflowError, IndexError, subprocess.CalledProcessError) as exc:
        receipt["error"] = f"{type(exc).__name__}: {exc}"
    receipt["files_sha256"] = {p.name: sha(p.read_bytes()) for p in sorted(out.iterdir())}
    (out / "receipt.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(run_id, "exit", receipt["exit"], receipt.get("error", ""), receipt.get("mismatches", ""))
    return receipt["exit"]


if __name__ == "__main__":
    raise SystemExit(main())
