"""Recompute metrics available in the frozen speech test result, without inference."""
import argparse
from datetime import datetime, timezone
from fractions import Fraction
import hashlib
import json
from pathlib import Path
import subprocess
from uuid import uuid4


PATH = "v2/evidence/g1/test_once"


def inspect(result, model, freeze_hashes, split):
    if (result["model"] != model["model"] or result["model_sha256"] != model["model_sha256"]
            or result["freeze_manifest_sha256"] not in freeze_hashes
            or result["clips"] != split["clips"]["test"]
            or result["speakers"] != split["speakers"]["test"]):
        raise ValueError("model, freeze or test split identity mismatch")
    classes = result["classes"]
    matrix = result["confusion_matrix"]
    n = len(classes)
    if (len(set(classes)) != n or set(classes) != split["per_class"]["test"].keys()
            or len(matrix) != n or any(len(row) != n for row in matrix)
            or any(type(value) is not int or value < 0 for row in matrix for value in row)):
        raise ValueError("invalid confusion matrix")
    if {name: sum(row) for name, row in zip(classes, matrix)} != split["per_class"]["test"]:
        raise ValueError("class supports differ from the freeze")
    columns = [sum(col) for col in zip(*matrix)]
    diagonal = [row[i] for i, row in enumerate(matrix)]
    correct = sum(diagonal)
    accuracy = Fraction(correct, result["clips"])
    f1 = sum(Fraction(2 * diagonal[i], sum(matrix[i]) + columns[i]) for i in range(n)) / n
    fp32_correct = round(result["fp32_acc"] * result["clips"])
    fp32 = Fraction(fp32_correct, result["clips"])
    change = 100 * (accuracy - fp32)
    for key, value in (("int8_acc", accuracy), ("int8_macro_f1", f1),
                       ("fp32_acc", fp32), ("int8_minus_fp32_pp", change)):
        if abs(result[key] - float(value)) > 1e-12:
            raise ValueError(f"{key} is inconsistent with the available evidence")
    return {"int8_correct": correct, "int8_acc": float(accuracy), "int8_macro_f1": float(f1),
            "fp32_correct_implied_by_report": fp32_correct,
            "int8_minus_fp32_pp": float(change), "passes_two_pp_drop_limit": change >= -2}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("hardware", type=Path)
    parser.add_argument("result_commit")
    parser.add_argument("freeze_receipt", type=Path)
    args = parser.parse_args()
    freeze = json.loads(args.freeze_receipt.read_bytes())
    folder = args.freeze_receipt.parent
    frozen = (folder / "upstream-freeze.json").read_bytes()
    digest = lambda data: hashlib.sha256(data).hexdigest()
    if digest(frozen) != freeze["files_sha256"]["upstream-freeze.json"] or freeze["exit"]:
        raise ValueError("freeze evidence is inconsistent")
    hashes = {digest(frozen), digest(frozen.replace(b"\n", b"\r\n"))}

    def git(*options):
        return subprocess.check_output(["git", "-C", str(args.hardware), *options])

    commit = git("rev-parse", "--verify", args.result_commit + "^{commit}").decode("ascii").strip()
    git("merge-base", "--is-ancestor", freeze["freeze_commit"], commit)
    outcomes, source = {}, {}
    for key, model in json.loads(frozen)["models"].items():
        path = f"{PATH}/{key}.json"
        raw = git("show", f"{commit}:{path}")
        value = json.loads(raw)
        if value["model_key"] != key:
            raise ValueError(f"wrong model key in {path}")
        source[path] = digest(raw)
        outcomes[key] = inspect(value, model, hashes, freeze["split"])
    run_id = datetime.now(timezone.utc).strftime("k2-speech-test-audit-%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    target = Path(__file__).resolve().parents[2] / "evidence" / run_id
    target.mkdir()
    report = {"run_id": run_id, "exit": 0, "result_commit": commit,
              "freeze_receipt_sha256": digest(args.freeze_receipt.read_bytes()), "source_sha256": source,
              "scope": "Recomputed INT8 confusion metrics and checked the FP32 denominator. "
                       "No predictions rerun. Speaker-bootstrap CI was not recomputed.",
              "results": outcomes}
    (target / "receipt.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
