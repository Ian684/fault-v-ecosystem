"""Random models through the whole 2.0 path, executed in FaultSim, and the model runs that the 2.0 RTL recorded.

records  Every recorded RTL run of a compiled model (two targets, twelve cases each) is repeated from the same memory
         image and input stream with the functional sequencer (fault-sim/seq_v2.py). Every output word must be equal.
models   Random networks inside the sequencer's limits go through `fv v2 compile` (lower_v2, the bound fv2c.py and fw2)
         in every firmware variant. Every hop must equal fault-nn/stream_v2.py, which is written from the numeric
         contract. Weights and biases must be unchanged after the run, and the stack must stay inside its space.
faults   Known faults are put into copies of fv2c.py and fv2_main.c. The run fails unless each of them is caught.
long     The firmware counts samples in 32 bits. Runs across the point where its counter goes back must stay exact, and
         two lines of the firmware before the fix (hardware ADR-0038) must be caught there.

  wsl -d Ubuntu-D -u anton --cd /mnt/e/Codex/fault-v-ecosystem --exec python3 -B tests/fuzz_v2_bound.py [--seed N]
"""
import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime, timezone
from functools import lru_cache
from itertools import islice
import json
from pathlib import Path
import random
import re
import shutil
import sys
import tempfile
from types import SimpleNamespace
from unittest import mock
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests"), *(str(ROOT / "packages" / name) for name in ("fault-cc", "fault-nn", "fault-sim"))]
import fv  # noqa: E402
import lower_v2  # noqa: E402
import native  # noqa: E402
import stream_v2  # noqa: E402
from core import Machine  # noqa: E402
from fuzz_compiler import random_conv  # noqa: E402
from seq_v2 import CAUSES, ModelBus, hop_records  # noqa: E402

TARGETS = ("fv2-pynq-k4_75", "fv2-pynq-h2t-k4_62")
RECORDS = ("k7-v2-nn-20261223T094515Z-ba8ad617", "k7-v2-nn-20261223T094515Z-7e844469")
JOBS, STEPS, PAINT = 4, 20_000_000, 0xA5A5A5A5
DMEM, STACK_TOP = 0x10000000, 0x10004000
WRAP = 1 << 32
START = "u32 t = 0, s0 = 0, hop = 0;\n    int fo __attribute__((unused)) = 0;"
OLD_START = ("n0 = n1 - FV2_ADV;", "n0 = (int)((t - FV2_HOP) / FV2_S) + fo;")
NO_FOLD = ("if (t >= 2u * 65536u * FV2_S) {", "if (0) {")
# Faults for the self-test: (file, name, text in the bound file, replacement)
FAULTS = [
    ("fv2c.py", "taps not reversed", "Wt[:, :, ::-1]", "Wt[:, :, ::1]"),
    ("fv2c.py", "input ring one word short", "fb = 1 if l == 0 else convs[l - 1][\"cout\"]\n        while",
     "fb = 1 if l == 0 else convs[l - 1][\"cout\"]\n        Cc -= 4 * (l == 0)\n        while"),
    ("fv2c.py", "stride and taps exchanged", "Ly[\"k\"] | Ly[\"s\"] << 16", "Ly[\"s\"] | Ly[\"k\"] << 16"),
    ("fv2c.py", "wrong step between filters", "(b + 4, Ly[\"a_s\"])", "(b + 4, Ly[\"a_s\"] + 1)"),
    ("fv2c.py", "hidden bias lost", "L.alloc(\"fc1.bias\", H, data=[int(v)", "L.alloc(\"fc1.bias\", H, data=[0 * int(v)"),
    ("fv2c.py", "head window one frame late", "k=T, s=hop // S", "k=T - 1, s=hop // S"),
    ("fw2/fv2_main.c", "samples not announced", "cmd(OP_INPUT, 0, FV2_HOP);", "cmd(OP_INPUT, 0, FV2_HOP - 4);"),
    ("fw2/fv2_main.c", "ring position kept at an epoch", "t = 0; s0 = 0;", "t = 0;"),
    ("fw2/fv2_main.c", "oldest frame counted twice", "frame_acc(idx - FV2_T, -1);", "if (idx > n0) frame_acc(idx - FV2_T, -1);"),
    ("fw2/fv2_main.c", "software rounding dropped", "(mag + (1LL << (sh - 1))) >> sh", "mag >> sh"),
    ("fw2/fv2_main.c", "no ReLU in software", "if (v < 0) v = 0;", "v &= 0xFF;"),
    ("fw2/fv2_main.c", "last of equal classes", "if (z > logits[best]) best = k;\n        }\n        SIO_OUT = best;",
     "if (z >= logits[best]) best = k;\n        }\n        SIO_OUT = best;"),
]


locked = lru_cache(lambda target: fv.staged_v2_target(target, True))


def hex_words(path):
    return [int(word, 16) for word in path.read_text().split()]


def execute(manifest, loads, inputs, stop=None, stack=(), steps=STEPS):
    """Run a memory image until the firmware waits for input (or has written `stop` words)."""
    bus = ModelBus(manifest, inputs)
    for addr, word in loads:
        if addr >= DMEM:
            bus.memory.write(addr, word)
    for addr in stack:
        bus.memory.write(addr, PAINT)
    machine = Machine([word for addr, word in loads if addr < DMEM], bus, extensions={"zmmul"})
    for _ in islice(iter(machine.step, None), steps):
        if stop and len(bus.output) >= stop:
            break
    return machine, bus


def recorded(item):
    """One run from an RTL receipt, repeated in FaultSim."""
    run, case = item
    folder = ROOT / "evidence" / run / case
    _, manifest = locked(json.loads((folder.parent / "receipt.json").read_text(encoding="utf-8"))["target"])
    loads = list(zip(hex_words(folder / "load_addr.hex"), hex_words(folder / "load_word.hex"), strict=True))
    rtl = [int(m[1], 16) for m in re.finditer(r"V2_OUT 0 \d+ \d+ (\w{8})", (folder / "verilator-run.stdout").read_text())]
    _, bus = execute(manifest, loads, hex_words(folder / "stream.hex"), stop=len(rtl))
    return dict(run=run, case=case, words=len(rtl), jobs=bus.sequencer.jobs, equal=bool(rtl) and bus.output == rtl)


def compiled(model, target, variant, hop, hops, folder, tools):
    """fv v2 compile of this model with the compiler and firmware in `tools`."""
    entry, manifest = locked(target)
    source = folder.with_suffix(".json")
    source.write_text(json.dumps(model))
    args = SimpleNamespace(model=source, hops=hops, hop=hop, variant=variant, output_dir=folder)
    with mock.patch.object(lower_v2, "bound_tools", lambda _: (tools / "fv2c.py", tools / "fw2/build.sh")):
        image = fv.compile_v2(args, entry, manifest)
    loads = [tuple(int(part, 16) for part in line.split()) for line in (folder / "load.hex").read_text().splitlines()]
    return SimpleNamespace(folder=folder, manifest=manifest, image=image, loads=loads)


def pack(samples):
    return [sum((value & 255) << 8 * i for i, value in enumerate(samples[at:at + 4])) for at in range(0, len(samples), 4)]


def check(built, model, hop, samples):
    """Run a compiled model and compare it. Returns (what is wrong or None, used stack bytes, free bytes)."""
    image, before = built.image, dict(built.loads)
    fed = [value for start, end in image["host_feed"] for value in samples[start:end]]
    symbols = re.findall(r"(\w+) \w __bss_end$", (built.folder / "firmware.stdout").read_text(), re.M)
    stack = range(int(symbols[0], 16), STACK_TOP, 4)
    machine, bus = execute(built.manifest, built.loads, pack(fed), stack=stack)
    reference = stream_v2.stream(native.parse(model, "0" * 64), samples, hop, epoch_at=image["epoch_at"])
    expected = [word for h, (logits, best, _) in enumerate(reference)
                for word in (0xF2000000 | h, *(value & 0xFFFFFFFF for value in logits), best)]
    used = next((STACK_TOP - addr for addr in stack if bus.memory.read(addr) != PAINT), 0)
    blobs = json.loads((built.folder / "manifest.json").read_text())["blobs"]
    constants = [bus.sequencer.byte_address(blob["word"] + i) for blob in blobs for i in range(blob["words"])
                 if blob["name"] not in ("h", "logits") and not blob["name"].startswith("ring")]
    if bus.sequencer.cause:
        wrong = f"sequencer error {CAUSES[bus.sequencer.cause]}"
    elif bus.output != expected:
        at = next((i for i, pair in enumerate(zip(bus.output, expected)) if pair[0] != pair[1]), min(len(bus.output), len(expected)))
        wrong = f"output word {at} of {len(expected)} differs, halt {machine.halt}"
    elif machine.halt is None or machine.halt[0] != 6 or bus.consumed != len(bus.inputs):
        wrong = f"does not wait for input at the end: halt {machine.halt}"
    elif any(bus.memory.read(addr) != before[addr] for addr in constants):
        wrong = "a weight or bias changed"
    elif used >= len(stack) * 4:
        wrong = "the stack reached the firmware's data"
    else:
        wrong = None
    return wrong, used, len(stack) * 4


def random_case(seed, index, work, tools):
    """A random legal model, its stream and its image. Draws again while the network does not fit the memories."""
    rng = random.Random(f"{seed}/{index}")
    refused = 0
    while True:
        model = random_conv(rng, unit=4)
        rows = model["fc2"]
        if len(rows["bias"]) > 1 and rng.random() < .5:                 # equal classes: the lower number must win
            a, b = rng.sample(range(len(rows["bias"])), 2)
            rows["weight"][a], rows["bias"][a] = list(rows["weight"][b]), rows["bias"][b]
        window = model["arch"]["window"]
        stride = native.parse(model, "0" * 64)["stride"]
        hop = stride * rng.choice((1, window // stride, rng.randint(1, window // stride)))
        hops = window // hop + rng.randint(3, 7)
        try:
            built = compiled(model, TARGETS[0], "state", hop, hops, work / f"m{index}-{refused}", tools)
        except ValueError as error:
            if "over capacity" not in str(error):
                raise
            refused += 1
            continue
        reach = rng.choice((3, 40, 127, 127))
        samples = rng.choices((-128, 127) if rng.random() < .15 else range(-reach - (reach == 127), reach + 1), k=hop * hops)
        blobs = json.loads((built.folder / "manifest.json").read_text())["budget"]
        info = dict(head=model["arch"]["head"], stride=stride, frames=window // stride, hop=hop, hops=hops, refused=refused,
                    kernels=[[c["k"], c["s"], c["cout"]] for c in model["convs"]], bytes=blobs["model_total"])
        return model, info, samples, built


def variants(info):
    return ("state", "epoch", "dense", "fast_gap") if info["head"] == "gap" else ("state", "epoch", "dense")


def random_model(seed, index, work):
    model, info, samples, state = random_case(seed, index, work, work / TARGETS[0])
    hop, hops, wrong, stacks = info["hop"], info["hops"], [], []
    second = compiled(model, TARGETS[1], "state", hop, hops, work / f"m{index}-second", work / TARGETS[1])
    if second.loads != state.loads:
        wrong.append("the compilers of the two targets give different images")
    for variant in variants(info):
        built = state if variant == "state" else compiled(model, TARGETS[0], variant, hop, hops, work / f"m{index}-{variant}",
                                                          work / TARGETS[0])
        why, used, free = check(built, model, hop, samples)
        wrong += [f"model {index}, {variant}: {why}"] if why else []
        stacks.append((used, free))
    return dict(info, failures=wrong, stack_bytes=max(used for used, _ in stacks), stack_free=min(free for _, free in stacks))


def changed_tools(work, folder, file, *changes):
    shutil.copytree(work / TARGETS[0], folder)
    text = (folder / file).read_text(encoding="utf-8")
    for old, new in changes:
        if text.count(old) != 1:
            raise ValueError(f"{file}: a change must fit exactly one place, not {text.count(old)}: {old}")
        text = text.replace(old, new)
    (folder / file).write_text(text, encoding="utf-8")
    return folder


def caught(seed, number, work, models):
    """Try models against one planted fault until a check fails."""
    file, name, old, new = FAULTS[number]
    folder = work / f"fault{number}"
    tools = changed_tools(work, folder, file, (old, new))
    for index in range(models):
        model, info, samples, state = random_case(seed, index, folder, tools)
        for variant in variants(info):
            built = state if variant == "state" else compiled(model, TARGETS[0], variant, info["hop"], info["hops"],
                                                              folder / f"x{index}-{variant}", tools)
            why, *_ = check(built, model, info["hop"], samples)
            if why:
                return dict(fault=name, file=file, caught_by=f"model {index}, {variant}", how=why)
    return dict(fault=name, file=file, caught_by=None)


def long_stream(name, head, variant, second_stride, hop, frames, expected, fault, work):
    """Start 65536 frames before the counter goes back, in the state that so many zero samples leave: empty rings, because
    no layer has a bias. The counter goes back at 2^32 samples if the total stride and the number of frames are powers of
    two (and in the firmware without the fold), otherwise at 131072 frames, where 65536 of them move into `fo`."""
    rng = random.Random(name)

    def layer(cin, k):
        return dict(cin=cin, cout=4, k=k, s=k, M=16384, shift=21, bias=[0] * 4,
                    weight=[[[rng.randint(-60, 100) for _ in range(k)] for _ in range(cin)] for _ in range(4)])
    convs, stride = [layer(1, 4), layer(4, second_stride), layer(4, 1)], 4 * second_stride
    inputs = 4 if head == "gap" else 4 * frames
    model = dict(format=native.FORMAT, classes=["a", "b"], convs=convs,
                 fc1=dict(input="frame_sum" if head == "gap" else "frames", fan_in=inputs, M=16384, shift=27 if head == "gap" else 24,
                          bias=[0] * 4, weight=[[rng.randint(-20, 100) for _ in range(inputs)] for _ in range(4)]),
                 fc2=dict(weight=[[rng.randint(-100, 100) for _ in range(4)] for _ in range(2)], bias=[0, 0]),
                 arch=dict(window=stride * frames, hidden=4, classes=2, head=head,
                           convs=[{k: c[k] for k in ("cin", "cout", "k", "s")} for c in convs]))
    # The sequencer counts frames in 16 bits: after a multiple of 2^16 frames it is where an epoch starts.
    folds = fault != NO_FOLD and (stride.bit_count() > 1 or frames.bit_count() > 1)
    end = stride << 17 if folds else WRAP
    start = (end - 1) // (stride << 16) * (stride << 16)
    wrap = (end - start - 1) // hop                                     # the hop in which the counter goes back
    hops = wrap + 6
    begin = START.replace("t = 0", f"t = {start}u").replace(")) = 0", f")) = {(frames - 1 << 16) if folds else 0}")
    tools = changed_tools(work, work / f"long-{name}", "fw2/fv2_main.c", (START, begin), *([fault] if fault else []))
    samples = [0] * ((wrap - 40) * hop) + rng.choices(range(-128, 128), k=(hops - wrap + 40) * hop)
    built = compiled(model, TARGETS[0], variant, hop, min(hops, 4096), tools / "image", tools)
    machine, bus = execute(built.manifest, built.loads, pack(samples), steps=3 * STEPS)
    reference = stream_v2.stream(native.parse(model, "0" * 64), samples, hop)
    records = [(r["logits"], r["class"]) for r in hop_records(bus.output, [0, 1])]
    wrong = [h for h, (logits, best, _) in enumerate(reference) if records[h:h + 1] != [(logits, best)]]
    after = wrong == list(range(wrap, hops))
    result = ("step limit reached" if machine.halt is None else "exact" if not wrong else "stops with BADCMD" if after and bus.sequencer.cause == 5
              else "wrong without an error" if after and not bus.sequencer.cause else f"unexpected: {wrong[:4]}")
    return dict(case=name, variant=variant, head=head, total_stride=stride, frames=frames, hop=hop, start_sample=start, hops=hops,
                counter_goes_back_at=end, wrap_in_hop=wrap, firmware_change=fault and fault[1],
                distinct_answers=len({tuple(logits) for logits, *_ in reference}), result=result, as_expected=result == expected)


LONG = [("gap", "gap", "state", 1, 256, 64, "exact", None), ("flat", "flat", "state", 1, 256, 64, "exact", None),
        ("running sum", "gap", "fast_gap", 1, 256, 64, "exact", None),
        ("48 frames, running sum", "gap", "fast_gap", 1, 128, 48, "exact", None),
        ("stride 12", "gap", "state", 3, 192, 16, "exact", None),
        ("stride 12, running sum", "gap", "fast_gap", 3, 192, 16, "exact", None),
        ("old first frame", "gap", "fast_gap", 1, 256, 64, "wrong without an error", OLD_START),
        ("no fold, stride 12", "gap", "state", 3, 192, 16, "stops with BADCMD", NO_FOLD),
        ("no fold, 48 frames, running sum", "gap", "fast_gap", 1, 128, 48, "wrong without an error", NO_FOLD)]


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--seed", type=int, default=20261222)
    parser.add_argument("--models", type=int, default=100)
    parser.add_argument("--fault-models", type=int, default=12, help="models tried against each planted fault")
    args = parser.parse_args()
    folder = ROOT / "evidence" / datetime.now(timezone.utc).strftime(f"fuzz-v2-bound-%Y%m%dT%H%M%SZ-{uuid4().hex[:8]}")
    folder.mkdir()
    result = dict(run_id=folder.name, exit=1, seed=args.seed, evidence_level="SIM",
                  boundary="FaultSim with the functional sequencer; only the recorded runs were also executed by the RTL")
    try:
        cases = [(run, path.parent.name) for run in RECORDS for path in sorted((ROOT / "evidence" / run).glob("*/stream.hex"))]
        with tempfile.TemporaryDirectory(prefix="fuzz-v2-") as tmp, ProcessPoolExecutor(JOBS) as pool:
            work = Path(tmp)
            for target in TARGETS:
                shutil.copytree(lower_v2.bound_tools(locked(target)[1])[0].parent, work / target)
            jobs = [[pool.submit(long_stream, *item, work) for item in LONG],
                    [pool.submit(caught, args.seed, number, work, args.fault_models) for number in range(len(FAULTS))],
                    [pool.submit(random_model, args.seed, index, work) for index in range(args.models)],
                    [pool.submit(recorded, case) for case in cases]]
            long, faults, models, records = ([job.result() for job in group] for group in jobs)
        failures = [failure for model in models for failure in model["failures"]]
        failures += [f"{r['run']} {r['case']}: differs from the RTL" for r in records if not r["equal"]]
        failures += [f"injected fault not caught: {fault['fault']}" for fault in faults if not fault["caught_by"]]
        failures += [f"long stream {item['case']}: {item['result']}" for item in long if not item["as_expected"]]
        result.update(
            records=dict(runs=len(records), words=sum(r["words"] for r in records), equal=sum(r["equal"] for r in records)),
            models=dict(heads=dict(Counter(m["head"] for m in models)), hops=sum(m["hops"] * len(variants(m)) for m in models),
                        redrawn_too_large=sum(m["refused"] for m in models), largest_bytes=max(m["bytes"] for m in models),
                        runs=sum(len(variants(m)) for m in models)),
            stack=dict(used=max(m["stack_bytes"] for m in models), free=min(m["stack_free"] for m in models)),
            faults=faults, long=long, failures=failures, exit=int(bool(failures)))
        (folder / "models.json").write_text(json.dumps(models, indent=0) + "\n")
        (folder / "records.json").write_text(json.dumps(records, indent=0) + "\n")
    except Exception as error:
        result["error"] = f"{type(error).__name__}: {error}"
        raise
    finally:
        sources = [Path(__file__).resolve(), ROOT / "fv.py", ROOT / "tests/fuzz_compiler.py", ROOT / "packages/fault-nn/stream_v2.py",
                   *(ROOT / "packages/fault-sim" / name for name in ("bus.py", "core.py", "custom.py", "seq_v2.py", "soc_v2.py")),
                   *(ROOT / "packages/fault-cc" / name for name in ("lower_v2.py", "native.py")),
                   *(path for path in lower_v2.BOUND.rglob("*") if path.is_file())]
        result["software_sha256"] = {p.relative_to(ROOT).as_posix(): fv.sha(p.read_bytes()) for p in sorted(sources)}
        result["files_sha256"] = {p.name: fv.sha(p.read_bytes()) for p in folder.iterdir()}
        (folder / "receipt.json").write_text(json.dumps(result, indent=1) + "\n")
    print(json.dumps({k: v for k, v in result.items() if k not in ("software_sha256", "files_sha256")}, indent=1))
    return result["exit"]


if __name__ == "__main__":
    sys.exit(main())
