"""UI04 on 2.0: prepare a board bundle with the public CLI and ingest an archived board JSONL against it.

For pu3_gap and kws10_gap: `fv v2 compile` builds the image, `fv v2 board-prepare` makes the bundle from it and the
RTL-verified input stream, and the bundle must hash exactly as the bundle the board ran (archived receipt
k7-v2-board-20261210T115444Z-447ef5c5). `fv v2 board-ingest` must then accept that run's JSONL when the expected
words are the RTL bench's output for the same image (boot 0 of the RTL NN evidence, which never touched the board).
Negatives: the JSONL of a different case against this bundle, one altered expected word, and a JSONL whose begin
record names another bundle hash must all be refused (exit 1). No board access.
Usage: python tests/run_v2_bundle.py
"""
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))
from run_v2_nn import CASES as NN_CASES, MODELS, ONNX  # noqa: E402

BOARD = "k7-v2-board-20261210T115444Z-447ef5c5"
BOARD_SHA = "7a904dbe56e57b828c6d4177b6ecc2646e353df2a3506de5b0b0fbdb88bbee14"
NN_RTL = "k7-v2-nn-20261210T102409Z-03684fef"
CASES = ("pu3_gap", "kws10_gap")


def fv(*args):
    done = subprocess.run([sys.executable, "-B", str(ROOT / "fv.py"), *map(str, args), "--target", "fv2-pynq-k4_75"],
                          cwd=ROOT, capture_output=True, timeout=900)
    return done.returncode, done.stdout.decode("utf-8", "replace"), done.stderr.decode("utf-8", "replace")


def main():
    run_id = datetime.now(timezone.utc).strftime("k6-v2-bundle-%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    evidence = ROOT / "evidence" / run_id
    evidence.mkdir()
    report = {"run_id": run_id, "exit": 1, "evidence_level": "BOARD_RECORD_REVIEW", "target": "fv2-pynq-k4_75",
              "scope": "CLI board-prepare / board-ingest for 2.0; archived board JSONL, no board access",
              "board_receipt": BOARD, "cases": {}, "negatives": {}}
    failures = []
    try:
        raw = (ROOT / "evidence" / BOARD / "receipt.json").read_bytes()
        if sha256(raw).hexdigest() != BOARD_SHA:
            raise ValueError("board receipt hash differs")
        archived = json.loads(raw)
        with tempfile.TemporaryDirectory(dir=ROOT / ".tooling") as temp:
            scratch = Path(temp)
            for case in CASES:
                _, name, kind, hops = next(item for item in NN_CASES if item[0] == case)
                image, bundle = scratch / f"image-{case}", scratch / f"bundle-{case}"
                code, _, err = fv("v2", "compile", ONNX / name / "model.onnx", "--hop", MODELS[name][0], "--variant",
                                  "state" if kind == "full_scale" else kind, "--hops", hops, "--output-dir", image)
                if code:
                    raise ValueError(f"{case}: compile failed: {err[-300:]}")
                rtl = ROOT / "evidence" / NN_RTL / case / "verilator-run.stdout"
                expected = [line.split()[4] for line in rtl.read_text(encoding="ascii").splitlines()
                            if line.startswith("V2_OUT 0 ")]
                (scratch / f"expected-{case}.hex").write_text("\n".join(expected) + "\n", encoding="ascii")
                stream = ROOT / ".tooling" / NN_RTL / case / "stream.hex"
                code, out, err = fv("v2", "board-prepare", image, "--input", stream, "--mode", "stream",
                                    "--results", len(expected), "--output-dir", bundle)
                if code:
                    raise ValueError(f"{case}: prepare failed: {err[-300:]}")
                prepared = json.loads(out)
                same = prepared["files_sha256"] == archived["cases"][case]["bundle_sha256"]
                code, out, _ = fv("v2", "board-ingest", bundle, ROOT / "evidence" / BOARD / f"{case}.jsonl",
                                  "--expected", scratch / f"expected-{case}.hex")
                verdict = json.loads(out)["verdict"] if out.strip() else "ERROR"
                report["cases"][case] = {"bundle_equals_board_bundle": same, "bundle": prepared["files_sha256"],
                                         "expected_words": len(expected), "ingest_exit": code, "ingest_verdict": verdict}
                if not same or code or verdict != "PASS":
                    failures.append(f"{case}: prepare/ingest did not reproduce the board run")
            # Negatives.
            bad = scratch / "expected-bad.hex"
            words = (scratch / "expected-pu3_gap.hex").read_text(encoding="ascii").split()
            words[7] = f"{int(words[7], 16) ^ 1:08x}"
            bad.write_text("\n".join(words) + "\n", encoding="ascii")
            tampered = scratch / "tampered.jsonl"
            lines = (ROOT / "evidence" / BOARD / "pu3_gap.jsonl").read_text(encoding="utf-8").splitlines()
            begin = json.loads(lines[0])
            begin["files_sha256"]["load.hex"] = "0" * 64
            tampered.write_text("\n".join([json.dumps(begin), *lines[1:]]) + "\n", encoding="utf-8")
            negatives = {
                "other case's JSONL": (scratch / "bundle-pu3_gap", ROOT / "evidence" / BOARD / "kws10_gap.jsonl",
                                       scratch / "expected-pu3_gap.hex"),
                "one expected word altered": (scratch / "bundle-pu3_gap", ROOT / "evidence" / BOARD / "pu3_gap.jsonl", bad),
                "begin names another bundle": (scratch / "bundle-pu3_gap", tampered, scratch / "expected-pu3_gap.hex"),
            }
            for label, (bundle, jsonl, expected) in negatives.items():
                code, out, _ = fv("v2", "board-ingest", bundle, jsonl, "--expected", expected)
                report["negatives"][label] = {"exit": code, "verdict": json.loads(out)["verdict"] if out.strip() else "ERROR"}
                if code != 1:
                    failures.append(f"negative accepted: {label}")
        if failures:
            raise ValueError("; ".join(failures))
        report["exit"] = 0
    except (OSError, ValueError, KeyError, StopIteration, subprocess.SubprocessError) as error:
        report["error"] = str(error)
    (evidence / "receipt.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(run_id, report["exit"], report.get("error", ""))
    return report["exit"]


if __name__ == "__main__":
    raise SystemExit(main())
