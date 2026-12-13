"""Matched host C activation comparison against the archived tune receipt and frozen oracle."""
import argparse
import ctypes as ct
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
from uuid import uuid4

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "packages/fault-lab"))
from audit_frozen_requantization import FREEZES, read_git

PRIOR = "k3-cc-native-20261204T124202Z-0487f51e"
PIN = "74fa83144e3a260998c1d2da278ebe9f699b753dc63690337ca62fbe6e583e13"


def digest(raw):
    return sha256(raw).hexdigest()


def require(ok, message):
    if not ok:
        raise ValueError(message)


def build(folder, model, stream, record):
    mode = "stream" if stream else "default"
    src = folder / f"{mode}.c"
    cmd = [sys.executable, "-B", "fv.py", "cc", "lower", str(model), "--format", "native",
           "--target", "fv1-asic-core", "--output", str(src)]
    ir = json.loads(subprocess.check_output(cmd + (["--stream-head"] if stream else []), cwd=ROOT))
    if not stream:
        require(digest(src.read_bytes()) == record["source_sha256"], "default C changed")
    nn = ROOT / "packages/fault-nn"
    library = folder / (mode + (".dll" if os.name == "nt" else ".so"))
    subprocess.run(["gcc", "-O2", "-Wall", "-Wextra", "-Werror", "-shared", "-fPIC", "-I", nn,
                    src, nn / "fault_nn.c", "-o", library], check=True, cwd=folder,
                   env=dict(os.environ, TMP=str(folder), TEMP=str(folder), TMPDIR=str(folder)))
    run = ct.CDLL(str(library)).fv_native_run
    byte, word, size = ct.c_int8, ct.c_int32, ct.c_size_t
    run.argtypes = [ct.POINTER(byte), size, ct.POINTER(byte), size, ct.POINTER(word), size, ct.POINTER(size)]
    plan = ir["lowering"]
    capacity = plan["workspace_bytes"]
    scratch = (byte * (capacity + 2))()
    buf = ct.cast(ct.byref(scratch, 1), ct.POINTER(byte))
    logits = (word * len(ir["classes"]))()
    label = size()

    def invoke(raw):
        signal = (byte * len(raw)).from_buffer_copy(raw)
        ct.memset(scratch, 85, len(scratch))
        for length, cap in ((len(raw), capacity - 1), (len(raw) - 1, capacity), (len(raw), capacity)):
            status = run(signal, length, buf, cap, logits, len(logits), ct.byref(label))
            require((status == 0) == (length == len(raw) and cap == capacity), "invalid status")
            require(scratch[0] == scratch[-1] == 85, "scratch guard overwritten")
        return {"logits": list(logits), "class": label.value}

    # Charge all declared activation arrays, even when hidden could reuse dead histories.
    hidden = len(ir["fc1"]["bias"])
    channels = ir["convs"][-1]["channels"]
    sums = 4 * (channels if ir["head"] == "gap" else hidden if stream else 1)
    peak = capacity + sums + hidden
    if stream:
        require(peak == plan["activation_buffer_bytes"], "inconsistent plan")
    return invoke, dict(c_sha256=digest(src.read_bytes()), rings=plan["ring_sizes"],
                        scratch=capacity, int32_arrays=sums, hidden=hidden, peak_bytes=peak)


def measure(args, report, local):
    prior = (ROOT / "evidence" / PRIOR / "receipt.json").read_bytes()
    require(digest(prior) == PIN, "prior receipt changed")
    records = json.loads(prior)["models"]
    for commit, manifest in FREEZES.values():
        frozen = json.loads(read_git(args.hardware, commit, "models/manifests/" + manifest))
        oracle = read_git(args.hardware, commit, "reference/oracle.py")
        for name, item in frozen["models"].items():
            ref = records[name]
            data = read_git(args.hardware, commit, item["model"])
            require(commit == ref["commit"] and digest(data) == ref["model_sha256"] == item["model_sha256"]
                    and digest(oracle) == ref["oracle_sha256"], "model or oracle mismatch")
            folder = local / name
            folder.mkdir()
            model = folder / "model.json"
            model.write_bytes(data)
            scope = {}
            exec(compile(oracle, "pinned_oracle.py", "exec"), scope)
            golden = scope["Oracle"](json.loads(data))
            first = ref["cases"][0]
            sample = (args.cache / PRIOR / (name + ".int8")).read_bytes()
            require(digest(sample) == first["input_sha256"] and len(sample) == first["samples"], "tune mismatch")
            base, a = build(folder, model, False, ref)
            opt, b = build(folder, model, True, ref)
            saved = a["peak_bytes"] - b["peak_bytes"]
            cases = []
            report["models"][name] = dict(commit=commit, model_sha256=digest(data), oracle_sha256=digest(oracle),
                baseline=a, optimized=b, reduction_pct=round(100 * saved / a["peak_bytes"], 3),
                meets_20pct=5 * saved >= a["peak_bytes"], cases=cases)
            stride = golden.total_stride
            for extra in (0, stride, 3 * stride, len(sample) + stride):
                raw = sample + bytes((i * 73 + 128) % 256 for i in range(extra))
                expected = golden.window(np.frombuffer(raw, dtype=np.int8).astype(np.int64), len(raw) - 1)
                truth = dict(logits=expected["logits"], **{"class": expected["cls"]})
                actual, optimized = base(raw), opt(raw)
                cases.append(dict(samples=len(raw), input_sha256=digest(raw), oracle=truth,
                                  baseline=actual, optimized=optimized, archived_tune=extra == 0))
                if not extra:
                    require(all(first[k] == v for k, v in truth.items()), "archive mismatch")
                require(actual == optimized == truth, "raw output mismatch")
    require(report["models"].keys() == records.keys() and len(records) == 4, "incomplete scope")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--hardware", type=Path, default=Path("E:/Codex/Fault_V2_Diamond/fault-v"))
    parser.add_argument("--cache", type=Path, default=ROOT.parent / "fault-v-ecosystem/.tooling")
    args = parser.parse_args()
    run = datetime.now(timezone.utc).strftime("o06-%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    out = ROOT / "evidence" / run
    out.mkdir()
    local = ROOT / ".tooling" / run
    local.mkdir(parents=True)
    print(run, flush=True)
    report = dict(run_id=run, exit=1, evidence_level="HOST", target="fv1-asic-core",
                  command="python -B tests/run_o06.py", prior=PRIOR, prior_sha256=PIN,
                  scope="Declared activation arrays in generated C. No cycles, link, RTL or board claim.",
                  models={})
    try:
        report["hardware_commit"] = json.loads((ROOT / "contracts/fv1-asic-core.json").read_bytes())["hardware_commit"]
        report["gcc"] = subprocess.check_output(["gcc", "-dumpversion"], text=True).strip()
        report["sources_sha256"] = {p.relative_to(ROOT).as_posix(): digest(p.read_bytes())
            for p in [Path(__file__).resolve(), ROOT / "fv.py", ROOT / "packages/fault-cc/native.py",
                      *sorted(ROOT.glob("packages/fault-cc/native*.c")), ROOT / "packages/fault-nn/fault_nn.c"]}
        measure(args, report, local)
        report["exit"] = 0
    except Exception as error:
        report["error"] = repr(error)
        raise
    finally:
        (out / "receipt.json").write_text(json.dumps(report, indent=2, default=int) + "\n",
                                          encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
