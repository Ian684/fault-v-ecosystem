"""Does `fv v2 prove` say PROVEN exactly when it may?

records  Every image that the 2.0 RTL ran (k7-v2-nn) is proven for the default stream length.
models   Random networks (from fuzz_v2_bound.py) are compiled in every firmware variant. Each image must be proven.
faults   Known faults are put into copies of the bound compiler and firmware. Each must give a real counterexample, and an
         image whose output is wrong for the stream of fuzz_v2_bound.py must never be proven.
flips    One random bit of a compiled image is changed. A proven image must still equal the reference on random streams.

  wsl -d Ubuntu-D -u anton --cd /mnt/e/Codex/fault-v-ecosystem --exec python3 -B tests/fuzz_prove_v2.py [--seed N]
"""
import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime, timezone
import json
from pathlib import Path
import random
import shutil
import sys
import tempfile
import time
from uuid import uuid4

from fuzz_v2_bound import (FAULTS, RECORDS, ROOT, TARGETS, changed_tools, check, compiled, fv, hex_words, locked, lower_v2,
                           native, random_case, variants)
import native_onnx  # noqa: E402
import prove_v2  # noqa: E402

ONNX = ROOT / "evidence/k8-scenario-b-onnx-20261207T123622Z-da4c8ddb"
LIMIT = 300_000                                            # instructions for each hop of a small random network


def recorded(run, case):
    folder = ROOT / "evidence" / run / case
    receipt = json.loads((folder.parent / "receipt.json").read_text(encoding="utf-8"))
    _, manifest = locked(receipt["target"])
    row = receipt["models"][case]
    ir = native_onnx.import_model(ONNX / row["model"] / "model.onnx")
    variant = "state" if row["firmware_variant"] == "full_scale" else row["firmware_variant"]
    image = {"variant": variant, "hop": row["hop"], "epoch_at": row["epoch_at"]}
    loads = list(zip(hex_words(folder / "load_addr.hex"), hex_words(folder / "load_word.hex"), strict=True))
    start = time.perf_counter()
    report, _ = prove_v2.prove(ir, image, loads, manifest)
    return dict(run=run, case=case, load_sha256=fv.sha((folder / "load_word.hex").read_bytes()), result=report["result"],
                hops=report["hops"], reason=report.get("reason"), seconds=round(time.perf_counter() - start, 1))


def proven(built, model, hops):
    return prove_v2.prove(native.parse(model, "0" * 64), built.image, built.loads, built.manifest, hops, LIMIT)


def random_model(seed, index, work, flips):
    model, info, samples, state = random_case(seed, index, work, work / TARGETS[0])
    ir, hop, hops, rows, changed = native.parse(model, "0" * 64), info["hop"], info["hops"], [], []
    for variant in variants(info):
        built = state if variant == "state" else compiled(model, TARGETS[0], variant, hop, hops, work / f"m{index}-{variant}",
                                                          work / TARGETS[0])
        report, _ = proven(built, model, hops)
        rows.append(dict(model=index, variant=variant, hops=hops, result=report["result"], reason=report.get("reason")))
    rng = random.Random(f"{seed}/{index}/flips")
    used = [i for i, (_, word) in enumerate(state.loads) if word]
    for _ in range(flips):
        at, bit, bad = rng.choice(used), rng.randrange(32), list(state.loads)
        bad[at] = bad[at][0], bad[at][1] ^ 1 << bit
        state.loads, good = bad, state.loads
        report, _ = proven(state, model, hops)
        wrong = report["result"] == "PROVEN" and prove_v2.counterexample(
            ir, state.image, bad, state.manifest, hops, LIMIT, prove_v2.random_streams(hops * hop, 8))
        changed.append(dict(model=index, address=f"0x{bad[at][0]:08x}", bit=bit, result=report["result"], unsound=bool(wrong)))
        state.loads = good
    return rows, changed


def fault(seed, number, work, models):
    """Models against one planted fault, until one gives a counterexample."""
    file, name, old, new = FAULTS[number]
    folder = work / f"fault{number}"
    tools, tried = changed_tools(work, folder, file, (old, new)), Counter()
    for index in range(models):
        model, info, samples, state = random_case(seed, index, folder, tools)
        for variant in variants(info):
            built = state if variant == "state" else compiled(model, TARGETS[0], variant, info["hop"], info["hops"],
                                                              folder / f"x{index}-{variant}", tools)
            report, _ = proven(built, model, info["hops"])
            tried[report["result"]] += 1
            why, *_ = check(built, model, info["hop"], samples)
            if why and report["result"] == "PROVEN":
                return dict(fault=name, file=file, unsound=f"model {index}, {variant}: {why}")
            if report["result"] == "DIFFERS":
                return dict(fault=name, file=file, found_by=f"model {index}, {variant}", reason=report["reason"],
                            counterexample=report["counterexample"], images=dict(tried))
    return dict(fault=name, file=file, found_by=None, images=dict(tried))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--seed", type=int, default=20261222)
    parser.add_argument("--models", type=int, default=40)
    parser.add_argument("--flips", type=int, default=4, help="changed images for each random model")
    parser.add_argument("--fault-models", type=int, default=12)
    parser.add_argument("--records", default="*", help="which recorded images, as a file name pattern")
    parser.add_argument("--jobs", type=int, default=3)
    parser.add_argument("--trial", action="store_true", help="print the result only, write no evidence")
    args = parser.parse_args()
    parent = Path(tempfile.gettempdir()) if args.trial else ROOT / "evidence"
    folder = parent / datetime.now(timezone.utc).strftime(f"prove-v2-%Y%m%dT%H%M%SZ-{uuid4().hex[:8]}")
    folder.mkdir()
    result = dict(run_id=folder.name, exit=1, seed=args.seed, evidence_level="SIM",
                  boundary="terms on FaultSim's CPU and sequencer models; the RTL ran the recorded images but is not proven")
    try:
        cases = {}                                         # the two targets share their compiler, so most images are equal
        for run in RECORDS:
            for path in sorted((ROOT / "evidence" / run).glob(f"{args.records}/load_word.hex")):
                cases.setdefault((path.parent.name, path.read_bytes()), (run, path.parent.name))
        with tempfile.TemporaryDirectory(prefix="prove-v2-") as tmp, ProcessPoolExecutor(args.jobs) as pool:
            work = Path(tmp)
            shutil.copytree(lower_v2.bound_tools(locked(TARGETS[0])[1])[0].parent, work / TARGETS[0])
            jobs = [[pool.submit(recorded, *case) for case in sorted(cases.values(), key=lambda case: "kws" not in case[1])],
                    [pool.submit(fault, args.seed, number, work, args.fault_models) for number in range(len(FAULTS))],
                    [pool.submit(random_model, args.seed, index, work, args.flips) for index in range(args.models)]]
            records, faults, models = ([job.result() for job in group] for group in jobs)
        rows, flips = ([row for model in models for row in model[part]] for part in (0, 1))
        failures = [f"not proven: {row}" for row in records + rows if row["result"] != "PROVEN"]
        failures += [f"wrong image proven: {row}" for row in flips if row["unsound"]]
        failures += [f"planted fault: {row}" for row in faults if row.get("unsound") or not row["found_by"]]
        result.update(records=records, models=dict(networks=args.models, images=len(rows), hops=sum(row["hops"] for row in rows)),
                      flips=dict(Counter(row["result"] for row in flips)), faults=faults, failures=failures, exit=int(bool(failures)))
        (folder / "models.json").write_text(json.dumps(rows, indent=0) + "\n")
        (folder / "flips.json").write_text(json.dumps(flips, indent=0) + "\n")
    except Exception as error:
        result["error"] = f"{type(error).__name__}: {error}"
        raise
    finally:
        sources = [Path(__file__).resolve(), ROOT / "fv.py", *(ROOT / "tests" / name for name in ("fuzz_v2_bound.py", "fuzz_compiler.py")),
                   ROOT / "packages/fault-nn/stream_v2.py",
                   *(ROOT / "packages/fault-sim" / name for name in ("bus.py", "core.py", "custom.py", "seq_v2.py", "soc_v2.py")),
                   *(ROOT / "packages/fault-cc" / name for name in ("lower_v2.py", "native.py", "native_onnx.py", "proof_terms.py", "prove_v2.py"))]
        result["software_sha256"] = {p.relative_to(ROOT).as_posix(): fv.sha(p.read_bytes()) for p in sorted(sources)}
        result["files_sha256"] = {p.name: fv.sha(p.read_bytes()) for p in folder.iterdir()}
        (folder / "receipt.json").write_text(json.dumps(result, indent=1) + "\n")
    print(json.dumps({k: v for k, v in result.items() if k not in ("software_sha256", "files_sha256", "records", "faults")}, indent=1))
    for row in records + faults:
        print(json.dumps(row)[:230])
    return result["exit"]


if __name__ == "__main__":
    sys.exit(main())
