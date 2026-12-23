"""Is the bound of `fv v2 time` (packages/fault-cc/time_v2.py) never exceeded, and how close do real runs come to it?

Random networks (fuzz_v2_bound.py) and the bearing alarm of examples/ are compiled with the bound firmware. Each image runs on
the clock of FaultSim, which tests/run_v2_timed.py compares with the RTL, with several streams: random, extreme, and constant.
Each stream runs twice: from the start, and with the sample counter moved close to the largest value that it can have, where
the divisions take longest. No hop may take longer than the bound.

Random programs check the analysis itself: with random input words, their time must stay below the bound, and every register and
memory word must be one of the values that the analysis allows.

Then known errors are put into the analysis. The run fails unless a network or a program shows each of them.

  wsl -d Ubuntu-D -u anton --cd /mnt/e/Codex/fault-v-ecosystem --exec python3 -B tests/fuzz_time_v2.py [--seed N] [--trial]
"""
import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime, timezone
import json
from math import lcm
from pathlib import Path
import random
import shutil
import sys
import tempfile
import time
import types
from uuid import uuid4

from fuzz_v2_bound import DMEM, ROOT, TARGETS, compiled, fv, locked, lower_v2, native, pack, random_case
from custom import MASK  # noqa: E402
from isa_cases import branch, imm, reg, store  # noqa: E402
import trained_onnx  # noqa: E402
import time_v2  # noqa: E402
from v2_timed import ClockedBus, ClockedMachine, hop_times  # noqa: E402

SOURCE = ROOT / "packages/fault-cc/time_v2.py"
EXAMPLE = ROOT / "examples/bearing-alarm"
# (text, replacement) pairs
FAULTS = {
    "the shorter side of a decision counts": ("max(time, other_time)", "min(time, other_time)"),
    "a division makes one shift less": ("shifts = 32 -", "shifts = 31 -"),
    "a division never subtracts": ("6 * (shifts + 1)", "4 * (shifts + 1)"),
    "the sample counter keeps its first values": ("UNKNOWN if i in registers else value", "value", "dict.fromkeys(words, UNKNOWN)", "()",
                                                  "if all(covers(", "if rounds or all(covers("),
    "the engine's results are known": ("UNKNOWN if addr & ~3 in self.engine_words else ", ""),
    "a register keeps the value of one side": ("[together(a, b) for a, b in zip(one, other)]", "one"),
    "a memory word keeps the value of one side": ("together(stores.get(word, old), other_stores.get(word, old))", "stores.get(word, old)"),
    "signed words compare like unsigned ones": ("less(a, b, f3 < 6)", "less(a, b, False)"),
    "an unknown sign becomes zero": ("(signed(part, bits) & MASK for part in parts)", "(next(parts), next(parts))"),
    "carries of a sum are known": ("| least ^ x ^ y ^ most ^ (x | p) ^ (y | q)", ""),
    "n and n + 1 are equal": ("a[2][1] == b[2][1]", "True"),
    "the wait for the sequencer is not counted": ("self.cycle - 1 + self.longest[value[0] >> 16]", "self.cycle"),
}


def changed(fault):
    """The analysis with one known error."""
    text = SOURCE.read_text(encoding="utf-8")
    for old, new in zip(FAULTS[fault][::2], FAULTS[fault][1::2]):
        if text.count(old) != 1:
            raise ValueError(f"{fault}: the text is there {text.count(old)} times")
        text = text.replace(old, new)
    module = types.ModuleType("changed")
    exec(compile(text, "changed", "exec"), module.__dict__)
    return module


def measured(built, ir, samples, late):
    """Hop times of one stream. `late`: after some hops the sample counter moves close to its largest value."""
    image, hop, size = built.image, built.image["hop"], len(ir["classes"]) + 2
    bus = ClockedBus(built.manifest, pack(samples))
    for addr, word in built.loads:
        if addr >= DMEM:
            bus.memory.write(addr, word)
    machine = ClockedMachine([word for addr, word in built.loads if addr < DMEM], bus)
    if late:
        places = None
        for at in (2, 3):                                  # after two hops only the counter has these two values
            while len(bus.output) < at * size:
                machine.step()
            found = {("register", i) for i, value in enumerate(machine.registers) if value == at * hop}
            found |= {("memory", addr) for addr, value in bus.memory.words.items() if value == at * hop and addr >= 0x10003800}
            places = found if places is None else places & found
        frames, stride = ir["frames"], ir["stride"]
        folds = stride & stride - 1 or frames & frames - 1
        step = lcm(hop, stride * frames)
        more = ((131072 * stride if folds else 1 << 32) - 8 * hop - at * hop) // step * step
        if not places or more <= 0:
            return None
        for kind, where in places:                         # the counter and its copies
            table = machine.registers if kind == "register" else bus.memory.words
            table[where] += more
        total = 1                                          # the sequencer counts the frames of each ring in 16 bits
        for ring, layer in enumerate([None, *ir["convs"]]):
            total *= layer["stride"] if layer else 1
            for table in (bus.sequencer.newest, bus.sequencer.released):
                table[ring] = table[ring] + more // total & 0xFFFF
    while machine.step():
        pass
    if machine.halt[0] != 6 or bus.sequencer.cause:
        raise ValueError(f"the program stopped: {machine.halt}, sequencer {bus.sequencer.cause}")
    return hop_times(bus, size)


def program(rng):
    """Random arithmetic, memory accesses and forward branches on input words and constants; two output words at the end."""
    words = [0x10000137, 0x200021B7]                       # x2 = DMEM, x3 = stream
    words += [imm(0x03, number, 2, 3, 0) for number in range(8, 12)]
    words += [imm(0x13, number, 0, 0, rng.choice((0, 1, 4, 127, 255, 2047, -1, -128))) for number in range(12, 16)]
    for _ in range(rng.randint(10, 60)):
        a, b, to = rng.randint(8, 15), rng.randint(8, 15), rng.randint(8, 15)
        kind = rng.random()
        if kind < .3:
            f3 = rng.choice((0, 0, 0, 2, 3, 4, 6, 7, 7, 1, 5))
            value = rng.randrange(32) | rng.choice((0, 0x400)) * (f3 == 5) if f3 in (1, 5) else rng.choice((1, 3, 16, 255, -1, -16, rng.randrange(4096)))
            words.append(imm(0x13, to, f3, a, value))
        elif kind < .55:
            f3, f7 = rng.choice([(f3, 0) for f3 in range(8)] + [(0, 32), (5, 32), (0, 1), (0, 1), (1, 1), (2, 1), (3, 1)])
            words.append(reg(0x33, to, f3, a, b, f7))
        elif kind < .65:
            f3 = rng.randrange(3)
            words.append(store(f3, 2, a, rng.randrange(0, 32, 1 << f3)))
        elif kind < .75:
            f3 = rng.choice((0, 1, 2, 4, 5))
            words.append(imm(0x03, to, f3, 2, rng.randrange(0, 32, 1 << (f3 & 3))))
        else:
            words.append(branch(rng.choice((0, 1, 4, 5, 6, 7)), a, b, 4 * rng.randint(2, 6)))
    return words + [imm(0x13, 0, 0, 0, 0)] * 6 + [store(2, 3, 8, 8), store(2, 3, 9, 8), 0x00100073]


def programs(seed, count):
    """Random programs: what is wrong, and which planted errors they show."""
    manifest, wrong, shown = locked(TARGETS[0])[1], [], set()
    modules = {None: time_v2, **{fault: changed(fault) for fault in FAULTS}}
    for index in range(count):
        rng = random.Random(f"{seed}/{index}/program")
        code, data = program(rng), [rng.choice((0, 1, 0x80, rng.randrange(1 << 32))) for _ in range(8)]
        loads = [(4 * i, word) for i, word in enumerate(code)] + [(DMEM + 4 * i, word) for i, word in enumerate(data)]
        runs = []
        for _ in range(12):
            bus = ClockedBus(manifest, [rng.choice((0, 1, 5, MASK, 1 << 31, rng.randrange(1 << 32), rng.randrange(256))) for _ in range(4)])
            bus.load(DMEM, data)
            machine = ClockedMachine(code, bus)
            while len(bus.output) < 2:
                machine.step()
            runs.append((machine.cycle, machine.registers, bus.memory.words))
        for fault, module in modules.items():
            if fault in shown:
                continue
            bus = ClockedBus(manifest)
            bus.sequencer = module.NotingSequencer(bus.memory, DMEM, 0)
            walk = module.Walk({"classes": []}, loads, bus)
            try:
                bound, _ = walk.hop()
            except module.Unbounded:
                if fault is None:
                    wrong.append(f"program {index}: no bound")
                continue
            for cycles, registers, memory in runs:
                right = cycles <= bound and all(module.covers(general, module.known(value)) for general, value in zip(walk.registers, registers))
                right = right and all(module.covers(walk.memory[word], module.known(value)) for word, value in memory.items())
                if not right and fault is None:
                    wrong.append(f"program {index}: outside the bound")
                elif not right:
                    shown.add(fault)
    return wrong, sorted(shown)


def streams(rng, length):
    yield rng.choices(range(-128, 128), k=length)
    yield rng.choices((-128, 127), k=length)
    yield [rng.choice((-128, 127))] * length
    yield [0] * length


def network(seed, index, work):
    """One image of each variant: how the measured times compare with the bound, and which planted errors they show."""
    rng = random.Random(f"{seed}/{index}/time")
    if index < 0:
        raw, windows = (EXAMPLE / "network.onnx").read_bytes(), trained_onnx.load(EXAMPLE / "windows.npz")
        model, _ = trained_onnx.convert(raw, windows)
        state = compiled(model, TARGETS[0], "state", 256, 16, work / "bearing", work / TARGETS[0])
        info = dict(head=model["arch"]["head"], hop=256, hops=16)
    else:
        model, info, _, state = random_case(seed, index, work, work / TARGETS[0])
    ir, rows, shown = native.parse(model, "0" * 64), [], set()
    for variant in ("state", "fast_gap") if info["head"] == "gap" else ("state",):
        built = state if variant == "state" else compiled(model, TARGETS[0], variant, info["hop"], info["hops"], work / f"m{index}-{variant}",
                                                          work / TARGETS[0])
        row = dict(network=index, variant=variant, head=info["head"], hop=info["hop"], runs=0, late=0, hops=0, too_long=[])
        rows.append(row)
        try:
            bound = time_v2.bound(ir, built.image, built.loads, built.manifest)
        except time_v2.Unbounded as error:
            row["reason"] = str(error)
            continue
        most = dict(first_hop=0, hop=0, after_input=0)
        for late in (False, True):
            for samples in streams(rng, info["hops"] * info["hop"]):
                times = measured(built, ir, samples, late)
                if times is None:
                    continue
                row["runs"], row["late"], row["hops"] = row["runs"] + 1, row["late"] + late, row["hops"] + len(times)
                most["first_hop"] = max(most["first_hop"], times[0]["hop"])
                most["hop"] = max(most["hop"], *(time["hop"] for time in times[1:]))
                most["after_input"] = max(most["after_input"], *(time["after_input"] for time in times))
        row.update(bound={name: bound[name] for name in most}, longest=most, simulated=bound["simulated"]["hop"],
                   too_long=[name for name in most if most[name] > bound[name]])
        for fault in FAULTS if index < 12 else ():
            try:
                wrong = changed(fault).bound(ir, built.image, built.loads, built.manifest)
            except Exception:                              # an analysis that stops claims nothing
                continue
            if any(most[name] > wrong[name] for name in most):
                shown.add(fault)
    return rows, sorted(shown)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--seed", type=int, default=20261223)
    parser.add_argument("--networks", type=int, default=60)
    parser.add_argument("--programs", type=int, default=4000)
    parser.add_argument("--jobs", type=int, default=8)
    parser.add_argument("--trial", action="store_true", help="print the result only, write no evidence")
    args = parser.parse_args()
    start = time.perf_counter()
    parent = Path(tempfile.gettempdir()) if args.trial else ROOT / "evidence"
    folder = parent / datetime.now(timezone.utc).strftime(f"time-v2-%Y%m%dT%H%M%SZ-{uuid4().hex[:8]}")
    folder.mkdir()
    result = dict(run_id=folder.name, exit=1, seed=args.seed, evidence_level="SIM",
                  boundary="the bound against the clock of FaultSim; run_v2_timed.py compares that clock with the RTL")
    try:
        with tempfile.TemporaryDirectory(prefix="time-v2-") as tmp, ProcessPoolExecutor(args.jobs) as pool:
            work = Path(tmp)
            shutil.copytree(lower_v2.bound_tools(locked(TARGETS[0])[1])[0].parent, work / TARGETS[0])
            jobs = [pool.submit(network, args.seed, index, work) for index in range(-1, args.networks)]
            parts = [pool.submit(programs, f"{args.seed}/{part}", args.programs // 8) for part in range(8)]
            done, parts = [job.result() for job in jobs], [part.result() for part in parts]
        rows = [row for part, _ in done for row in part]
        faults = Counter({fault: 0 for fault in FAULTS})
        faults.update(fault for _, shown in done + parts for fault in shown)
        bounded = [row for row in rows if "bound" in row]
        ratios = sorted(row["bound"]["hop"] / row["longest"]["hop"] for row in bounded if row["late"])
        failures = [f"longer than the bound: {row}" for row in rows if row["too_long"]]
        failures += [failure for wrong, _ in parts for failure in wrong]
        failures += [f"no bound: network {row['network']}, {row['variant']}: {row['reason']}" for row in rows if "reason" in row]
        failures += [f"planted error not shown: {fault}" for fault, count in faults.items() if not count]
        result.update(networks=len(done), programs=args.programs, images=len(rows), runs=sum(row["runs"] for row in rows), late_runs=sum(row["late"] for row in rows),
                      hops=sum(row["hops"] for row in rows), bound_over_longest=dict(median=round(ratios[len(ratios) // 2], 4),
                      largest=round(ratios[-1], 4), smallest=round(ratios[0], 4)),
                      short_simulation_misses=round(max(row["longest"]["hop"] / row["simulated"] for row in bounded), 4),
                      faults=dict(faults), failures=failures, seconds=round(time.perf_counter() - start), exit=int(bool(failures)))
        (folder / "images.json").write_text(json.dumps(rows, indent=0) + "\n")
    except Exception as error:
        result["error"] = f"{type(error).__name__}: {error}"
        raise
    finally:
        sources = [Path(__file__).resolve(), ROOT / "fv.py", *(ROOT / "tests" / name for name in ("fuzz_v2_bound.py", "fuzz_compiler.py")),
                   *(ROOT / "packages/fault-sim" / name for name in ("bus.py", "core.py", "custom.py", "seq_v2.py", "soc_v2.py", "v2_timed.py")),
                   *(ROOT / "packages/fault-cc" / name for name in ("lower_v2.py", "native.py", "proof_terms.py", "prove_v2.py", "time_v2.py",
                                                                    "trained_onnx.py"))]
        result["software_sha256"] = {p.relative_to(ROOT).as_posix(): fv.sha(p.read_bytes()) for p in sorted(sources)}
        result["files_sha256"] = {p.name: fv.sha(p.read_bytes()) for p in folder.iterdir()}
        (folder / "receipt.json").write_text(json.dumps(result, indent=1) + "\n")
    print(json.dumps({k: v for k, v in result.items() if k not in ("software_sha256", "files_sha256")}, indent=1))
    print(folder)
    return result["exit"]


if __name__ == "__main__":
    sys.exit(main())
