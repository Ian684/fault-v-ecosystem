"""Independent G10b fold-10 SIM audit. Run with python -I -B tests/run_g10b_accuracy_audit.py.

ADR-0037 sections 1-3 and G10B_REPORT, with the accuracy window convention from
ptbxl/eval.py and scripts/pu_eval.py. No hardware code or dataset cache is loaded.
PTB-XL 1.0.3 (CC BY 4.0), Wagner et al., Scientific Data 7, 154 (2020),
PhysioNet (Goldberger et al., Circulation 101, 2000), doi:10.13026/kfzx-aw45.
"""
import argparse
import ast
import csv
from datetime import datetime, timezone
from hashlib import sha256
import io
import json
from pathlib import Path
import subprocess
import sys
from uuid import uuid4

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
REFERENCE = ROOT / "packages/fault-lab/int8_reference.py"
sys.path.insert(0, str(REFERENCE.parent))
import int8_reference as ref  # noqa: E402

HW = Path("E:/Codex/Fault_V2_Diamond/fault-v")
DATA = HW.parent / "data/ptbxl/extract/ptb-xl-a-large-publicly-available-electrocardiography-dataset-1.0.3"
PIN = "b52a28558424e7041dd082898687d89ae43bf611"
RUN = "v2/evidence/runs/g10b_test_accuracy_20261221T015848Z_86d6433"
CLASSES = ["NORM", "MI", "STTC", "CD", "HYP"]
BOOT = dict(draws=2000, seed=20261203, unit="patient")
CI = "int8_acc_ci95_patient_bootstrap"


def blob(path):
    return subprocess.check_output(["git", "-c", f"safe.directory={HW.as_posix()}", "-C", str(HW),
                                    "cat-file", "blob", f"{PIN}:{path}"])


def checked(raw, expected, name):
    actual = sha256(raw).hexdigest()
    if actual != expected:
        raise ValueError(f"{name}: SHA256 {actual} != {expected}")
    return raw


def fold10(statements, database):
    mapping = {r[""]: r["diagnostic_class"] for r in statements
               if r["diagnostic"] in ("1", "1.0") and r["diagnostic_class"]}
    records = {}
    for row in database:
        if int(row["strat_fold"]) != 10:
            continue
        codes = ast.literal_eval(row["scp_codes"])
        labels = {mapping[c] for c in codes if c in mapping}
        if len(labels) == 1:
            key = int(row["ecg_id"])
            if key in records:
                raise ValueError(f"duplicate ecg_id {key}")
            records[key] = (int(float(row["patient_id"])), CLASSES.index(labels.pop()), row["filename_hr"])
    return dict(sorted(records.items()))


def lead(header, samples, name):
    lines = [s.split() for s in header.decode("ascii").splitlines() if s.strip() and not s.startswith("#")]
    channels = lines[1:13]
    names = [s[-1] for s in channels]
    if (lines[0][1:4] != ["12", "500", "5000"] or len(channels) != 12 or names.count("II") != 1
            or any(s[1] != "16" for s in channels) or len(samples) != 120000):
        raise ValueError(f"{name}: unexpected WFDB layout")
    index = names.index("II")
    if channels[index][2] != "1000.0(0)/mV":
        raise ValueError(f"{name}: unexpected gain or baseline")
    return np.frombuffer(samples, "<i2").reshape(5000, 12)[:, index]


def dataset(identity):
    if not sys.flags.isolated:
        raise RuntimeError("PTB-XL requires python -I")
    sums = checked((DATA / "SHA256SUMS.txt").read_bytes(), identity["sums_sha256"], "SHA256SUMS.txt")
    hashes = {}
    for line in sums.decode().splitlines():
        digest, filename = line.split(maxsplit=1)
        hashes[filename] = digest

    def read(name):
        path = (DATA / name).resolve()
        path.relative_to(DATA.resolve())
        return checked(path.read_bytes(), hashes[name], name)

    def rows(name):
        return csv.DictReader(io.StringIO(read(name).decode("utf-8")))

    records = fold10(rows("scp_statements.csv"), rows("ptbxl_database.csv"))
    return records, read


def ends(length):
    # Inclusive sample indices. Discard the cold window ending at 1023.
    return range(1535, length, 512)


def predict(model, signals):
    batches = []
    for start in range(0, len(signals), 32):
        x = signals[start:start + 32].astype(np.float64)
        quantized = np.rint(x / model["input_scale"]).clip(-128, 127)
        frames = ref.integer_layers(model, quantized)
        blocks = ref.windows_at(model, frames, ends(x.shape[1]))
        batches.append(np.column_stack([ref.integer_head(model, block)[1] for block in blocks]))
    return np.vstack(batches)


def bootstrap(patients, hits, draws=2000, seed=20261203):
    """One row per record. Resample sorted patient IDs and pool all their windows."""
    ids, group = np.unique(patients, return_inverse=True)
    correct = np.bincount(group, weights=hits.sum(axis=1))
    total = np.bincount(group) * hits.shape[1]
    sample = np.random.default_rng(seed).integers(len(ids), size=(draws, len(ids)))
    rates = correct[sample].sum(axis=1) / total[sample].sum(axis=1)
    return np.quantile(rates, [0.025, 0.975]).tolist()


def metrics(labels, predictions, patients):
    truth = np.repeat(labels, predictions.shape[1])
    matrix = np.zeros((5, 5), dtype=np.int64)
    np.add.at(matrix, (truth, predictions.ravel()), 1)
    hits = predictions == np.asarray(labels)[:, None]
    precision = matrix.diagonal() / matrix.sum(axis=0).clip(min=1)
    recall = matrix.diagonal() / matrix.sum(axis=1).clip(min=1)
    f1 = [2*p*r/(p+r) if p+r else 0.0 for p, r in zip(precision, recall)]
    return dict(windows=hits.size, confusion_matrix=matrix.tolist(), int8_acc=float(hits.mean()),
                int8_macro_f1=float(np.mean(f1)), bootstrap=BOOT,
                int8_acc_ci95_patient_bootstrap=bootstrap(patients, hits, BOOT["draws"], BOOT["seed"]))


def compare(actual, target):
    return {key: {"computed": value, "hardware": target[key]}
            for key, value in actual.items() if value != target[key]}


def audit(result):
    meta = json.loads(blob(RUN + "/meta.json"))
    registry = json.loads(checked(blob("v2/benchmarks/g10b/registry.json"), meta["registry_sha256"], "registry"))
    raw = blob(RUN + "/accuracy.json")
    # The Windows evaluator hashed CRLF before Git normalized this report to LF.
    result["accuracy_git_sha256"] = sha256(raw).hexdigest()
    checked(raw.replace(b"\n", b"\r\n"), meta["accuracy_sha256"], "accuracy (CRLF)")
    target = json.loads(raw)
    locks = registry["locks"]["models"]
    if registry["frozen"] is not True or locks != meta["models_sha256"]:
        raise ValueError("unfrozen or inconsistent model locks")
    result.update(dataset=registry["dataset"], models_sha256=locks, accuracy_sha256=meta["accuracy_sha256"])
    models = {}
    for name in ("ecg5_flat", "ecg5_gap"):
        model = json.loads(checked(blob("v2/" + registry["models"][name]), locks[name], name))
        if model["classes"] != CLASSES or ref.geometry(model) != (32, 32):
            raise ValueError(f"{name}: wrong class order or geometry")
        models[name] = model

    records, read = dataset(registry["dataset"])
    patients = [p for p, _, _ in records.values()]
    labels = [y for _, y, _ in records.values()]
    counts = dict(records=len(records), patients=len(set(patients)))
    differences = compare(counts, target)
    result.update(counts, differences=differences, models={})
    if differences:
        result["observed_ecg_ids"] = list(records)
        return
    signals = np.stack([lead(read(path + ".hea"), read(path + ".dat"), path)
                        for _, _, path in records.values()])
    for name, model in models.items():
        expected = target["models"][name]
        actual = metrics(labels, predict(model, signals), patients)
        actual.update(primary=name == registry["primary"]["model"], model=registry["models"][name])
        delta = compare(actual, expected)
        if delta:
            differences[name] = delta
        result["models"][name] = dict(actual, fp32_acc_hardware_quote=expected["fp32_acc"])
    result["exit"] = int(bool(differences))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", action="store_true")
    args = parser.parse_args()
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    result = dict(run_id=f"k5-g10b-accuracy-{stamp}-{uuid4().hex[:8]}", exit=1, evidence_level="SIM",
                  hardware_commit=PIN, hardware_run=RUN, classes=CLASSES, numpy=np.__version__,
                  method="Fold 10 lead II, warm 1024/512 windows. Fresh default_rng per model, sorted patient IDs, "
                         "pooled window accuracy, linear percentile CI. Checked sums and consumed files only.",
                  software_sha256={p.relative_to(ROOT).as_posix(): sha256(p.read_bytes()).hexdigest()
                                   for p in (Path(__file__).resolve(), REFERENCE)})
    try:
        audit(result)
    except (ValueError, KeyError, OSError, RuntimeError, subprocess.CalledProcessError) as error:
        result["error"] = str(error)
    report = json.dumps(result, indent=2)
    print(report)
    if args.out:
        folder = ROOT / "evidence" / result["run_id"]
        folder.mkdir(parents=True)
        (folder / "receipt.json").write_text(report + "\n", encoding="utf-8")
    return result["exit"]


if __name__ == "__main__":
    sys.exit(main())
