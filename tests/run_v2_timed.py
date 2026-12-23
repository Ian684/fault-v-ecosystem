"""The clock of FaultSim for 2.0 (packages/fault-sim/v2_timed.py) against the 2.0 RTL, retirement by retirement.

Random networks inside the sequencer's limits, and the bearing alarm of examples/, are compiled in every firmware variant and run in
FaultSim and in the board's RTL with the same input. For every retired instruction both fold cycle, pc, instruction,
destination and value into a hash. Equal hashes mean that every instruction retires in the same cycle with the same value.

Random programs also give commands and use both memories while the sequencer works, which the firmware of a network never does.

Then known errors are put into the clock. The run fails unless the images expose each of them.

  wsl -d Ubuntu-D -u anton --cd /mnt/e/Codex/fault-v-ecosystem --exec python3 -B tests/run_v2_timed.py
      [--networks 24] [--programs 400] [--seed N] [--jobs 6] [--target fv2-pynq-k4_75] [--trial]
"""
import argparse
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime, timezone
import json
from pathlib import Path
import random
import shutil
import subprocess
import sys
import tempfile
import time
import types
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests"), *(str(ROOT / "packages" / name) for name in ("fault-cc", "fault-nn", "fault-sim"))]
import fuzz_v2_bound as bound  # noqa: E402
from isa_cases import branch, imm, load_value, reg, store  # noqa: E402
from run_rtl import hardware_blob, sha  # noqa: E402
import v2_target  # noqa: E402
from v2_timed import ClockedBus, ClockedMachine  # noqa: E402

HARDWARE = Path("/mnt/e/Codex/Fault_V2_Diamond/fault-v")
SOURCE = ROOT / "packages/fault-sim/v2_timed.py"
BENCH = ROOT / "tests/rtl/tb_v2_timed.svh"
SEED, STEP, MASK64 = 20261223, 1024, (1 << 64) - 1
VARIANTS = ("state", "epoch", "dense", "fast_gap")
FAULTS = {
    "a product takes ten cycles": ("PRODUCT, FENCE, LOAD, STORE = 6, 9,", "PRODUCT, FENCE, LOAD, STORE = 6, 10,"),
    "RQNT8 takes eleven cycles": ("(4, 1): 12", "(4, 1): 11"),
    "the CPU does not wait for the memory": ("self.cost += max(0, self.free - self.start - request)", "pass"),
    "a load asks one cycle earlier": ("MEMORY, ACCEPT = 7, 8", "MEMORY, ACCEPT = 6, 8"),
    "busy ends one cycle later": ("self.free = self.start + self.cost - 1 + busy", "self.free = self.start + self.cost + busy"),
    "writes never meet reads": ("queue[0] != bank", "True"),
    "the queue holds nine words": ("QUEUE, BANK_BITS = 8, 9", "QUEUE, BANK_BITS = 9, 9"),
    "banks of 256 words": ("QUEUE, BANK_BITS = 8, 9", "QUEUE, BANK_BITS = 8, 8"),
    "requantization takes six cycles": ("delay = 7 if", "delay = 6 if"),
    "a job leaves one cycle earlier": ("START, LEAVE = 3, 1, 4, 3", "START, LEAVE = 3, 1, 4, 2"),
    "an epoch does not count the change of ring": ("(frames * size >> 2) + 1", "(frames * size >> 2)"),
}


def changed(fault):
    """The clock with one known error."""
    text = SOURCE.read_text(encoding="utf-8")
    old, new = FAULTS[fault]
    if text.count(old) != 1:
        raise ValueError(f"{fault}: the text is there {text.count(old)} times")
    module = types.ModuleType("changed")
    exec(compile(text.replace(old, new), "changed", "exec"), module.__dict__)
    return module


def simulate(case, clock=None):
    """Hash after every STEP retirements, up to the last output word."""
    bus = (clock.ClockedBus if clock else ClockedBus)(case["manifest"], case["inputs"])
    for addr, word in case["loads"]:
        if addr >= bound.DMEM:
            bus.memory.write(addr, word)
    machine = (clock.ClockedMachine if clock else ClockedMachine)([word for addr, word in case["loads"] if addr < bound.DMEM], bus)
    value, count, steps = 0xCBF29CE484222325, 0, []
    while case["results"] is None or len(bus.output) < case["results"]:
        commit = machine.step()
        if commit is None and case["results"] is None and machine.halt[0] == 9:
            return steps + [(count, machine.cycle - 1, f"{value:016x}")]
        if commit is None:
            raise ValueError(f"{case['name']}: stopped early, {machine.halt}")
        pc, word, rd, result, _ = commit
        count += 1
        for part in (machine.cycle - 1, pc, word, rd, result):
            value = (value ^ part) * 0x100000001B3 & MASK64
        if count % STEP == 0 or len(bus.output) == case["results"]:
            steps.append((count, machine.cycle - 1, f"{value:016x}"))
        if clock and count >= case["short"]:
            break
    return steps


class Program:
    """A random program that works beside the sequencer: commands, then loads, stores and status reads at any moment of the
    job. The firmware of the networks never does this, because it waits for the sequencer first."""

    def __init__(self, seed):
        self.rng = rng = random.Random(f"program {seed}")
        self.used, self.bank = [], 512 * rng.randrange(10)
        self.code = [*load_value(1, 0x10000000), *load_value(2, 0x10010000), *load_value(3, 0x20001000), *load_value(6, 0x20001800)]
        for register in range(10, 18):
            self.code += load_value(register, rng.getrandbits(32))
        sizes = [4 * rng.randint(1, 5) for _ in range(3)]                       # bytes in a frame of each ring
        shapes = []
        for size in sizes[:2]:
            taps = rng.randint(1, 5)
            shapes.append((taps, rng.randint(1, taps)))
        shapes.append((rng.randint(1, 5), 1))
        frames = [taps + rng.randint(2, 8) for taps, _ in shapes]
        for ring, (size, count) in enumerate(zip(sizes, frames)):
            self.config(4 * ring, self.place(size * count // 4), count, size)
        entries = [(ring << 2 | ring + 1 << 5, *shapes[ring], sizes[ring + 1], shapes[ring][0] * sizes[ring] // 4, 1) for ring in (0, 1)]
        entries.append((1 | 2 << 2, *shapes[2], rng.randint(1, 40), shapes[2][0] * sizes[2] // 4, rng.randrange(2)))
        entries.append((2, 0, 0, rng.randint(1, 60), rng.randint(1, 4), rng.randrange(2)))
        for number, (kind, taps, stride, outputs, groups, requantize) in enumerate(entries):
            gap = rng.choice((0, 0, 1, 7))
            buffer = self.place(groups) if kind == 2 else 0
            self.config(0x40 + 8 * number, kind | rng.randrange(2) << 8 | requantize << 9, taps | stride << 16, outputs | groups << 16,
                        self.place(outputs * (groups + gap)), groups + gap, self.place(outputs), rng.randrange(1, 32768) | rng.randrange(8, 32) << 16,
                        (self.place(outputs) if number > 1 else 0) | buffer << 16)
        self.command(0, 0, 0)
        samples, ends = 0, [0, 0]
        for _ in range(rng.randint(4, 10)):
            count = shapes[0][1] * rng.randint(1, 2)
            samples += count
            self.command(1, 0, count)
            ends[0] = samples // shapes[0][1]
            self.command(2, 0, ends[0])
            ends[1] = ends[0] // shapes[1][1]
            self.command(2, 1, ends[1])
            for entry in (2, 3):
                if rng.random() < 0.7:
                    self.command(2, entry, 0)
            if rng.random() < 0.8:
                self.command(3, 2, ends[1] + shapes[2][1] - shapes[2][0] & 0xFFFF)
            if rng.random() < 0.15:
                self.command(*rng.choice(((0, 0, 0), (1, 7, 1), (2, 6, 0), (1, 0, 99))))
        self.wait()
        self.code.append(0x00100073)

    def place(self, words):
        """Free words, often in a bank that is in use already."""
        for _ in range(10000):
            low, high = self.rng.choice(((self.bank, self.bank + 512), (self.bank, self.bank + 512), (0, 4096), (4096, 5120)))
            at = self.rng.randrange(low, high)
            if at + words <= high and all(at + words <= start or end <= at for start, end in self.used):
                self.used.append((at, at + words))
                return at
        raise ValueError("no space")

    def config(self, address, *values):
        for value in values:
            self.code += [*load_value(5, value), store(2, 3, 5, 4 * address)]
            address += 1

    def wait(self):
        self.code += [imm(0x03, 5, 2, 6, 0), imm(0x13, 5, 7, 5, 2), branch(1, 5, 0, -8)]

    def command(self, operation, target, argument):
        rng = self.rng
        self.code += [*load_value(5, operation << 20 | target << 16 | argument & 0xFFFF), store(2, 3, 5, 0x400)]
        for _ in range(rng.choice((0, 1, 1, 2, 3, 6, 12))):
            rd, a, b = rng.choices(range(10, 18), k=3)
            kind = rng.choice(("load", "load", "store", "status", "alu", "alu", "product", "custom", "fence"))
            at = self.rng.randrange(512) * 4
            self.code.append({"load": imm(0x03, rd, 2, rng.choice((1, 2)), at), "store": store(2, rng.choice((1, 2)), a, at),
                              "status": imm(0x03, rd, 2, 6, 0), "alu": reg(0x33, rd, rng.randrange(8), a, b),
                              "product": reg(0x33, rd, rng.randrange(4), a, b, 1),
                              "custom": reg(0x0B, rd, f3 := rng.randrange(8), a, b, 1 if f3 > 3 else rng.randrange(2)),
                              "fence": 0x0FF0000F}[kind])
        if rng.random() < 0.6:
            self.wait()

    def case(self, seed, target):
        rng = self.rng
        words = self.code + [0] * (4096 - len(self.code))
        memory = [rng.getrandbits(32) for _ in range(5120)]
        loads = [(4 * i, word) for i, word in enumerate(words)]
        loads += [((0x10000000 if i < 4096 else 0x10010000 - 4 * 4096) + 4 * i, word) for i, word in enumerate(memory)]
        return {"name": f"program {seed}", "manifest": bound.locked(target)[1], "loads": loads, "inputs": [0], "results": None,
                "short": 1 << 30}


def build_bench(folder, target, hardware):
    entry, manifest, _, _ = v2_target.load(target, hardware)
    names = v2_target.rtl_paths(manifest, target)
    for name in names:
        raw = hardware_blob(hardware, entry["hardware_commit"], name)
        if sha(raw) != manifest["bitstream_sources"][name]["git_blob_sha256"]:
            raise ValueError(f"RTL source not bound by the manifest: {name}")
        (folder / Path(name).name).write_bytes(v2_target.verilator_patch(name, raw, target))
    text = hardware_blob(hardware, entry["hardware_commit"], "v2/verify/board/tb_board.sv").decode("ascii")
    head = text[text.index("module tb_board"):text.index("    string fi,")].replace("32'hC02", "32'd4")
    (folder / "tb_board.sv").write_text(f"`define SOC dut.g_soc.u_soc\n{head}{BENCH.read_text()}")
    (folder / "top.sv").write_text("module top; tb_board #(.CPU_REQ_REG(1),.CPU_REQ_DEC(1)) t(); endmodule\n")
    done = subprocess.run(["verilator", "--binary", "--timing", "-Wno-fatal", "-j", "4", "--top-module", "top",
                           *(Path(name).name for name in names), "tb_board.sv", "top.sv"], cwd=folder, capture_output=True, text=True)
    if done.returncode:
        raise ValueError(f"verilator: {done.stderr[-1500:]}")
    return folder / "obj_dir/Vtop"


def rtl(program, case, steps, folder):
    folder.mkdir()
    for name, words in (("load_addr", [a for a, _ in case["loads"]]),
                        ("load_word", [w for _, w in case["loads"]]), ("stream", case["inputs"])):
        (folder / f"{name}.hex").write_text("".join(f"{word:08x}\n" for word in words))
    done = subprocess.run([str(program), f"+inputs={len(case['inputs'])}", f"+last={steps[-1][0]}", f"+step={STEP}"], cwd=folder,
                          capture_output=True, text=True, timeout=1200)
    found = [tuple((int(a), int(b), c)) for a, b, c in (line.split()[1:] for line in done.stdout.splitlines() if line.startswith("V2_STEP"))]
    if done.returncode or "V2_DONE" not in done.stdout:
        raise ValueError(f"{case['name']}: RTL run failed: {done.stdout[-300:]} {done.stderr[-300:]}")
    return found


def cases_of(target, seed, index, work):
    """Images of one random network in every variant, or of the example for index -1."""
    tools = work / target
    if index < 0:
        import trained_onnx
        example = ROOT / "examples/bearing-alarm"
        data = trained_onnx.load(example / "windows.npz")
        model, _ = trained_onnx.convert((example / "network.onnx").read_bytes(), data)
        info = {"hop": 256, "hops": 8, "head": "flat"}
        samples = trained_onnx.steps_of(data[0][:2].ravel().astype(float), model["source"]["input_scale"]).tolist()
    else:
        model, info, samples, _ = bound.random_case(seed, index, work, tools)
    cases = []
    for variant in bound.variants(info):
        built = bound.compiled(model, target, variant, info["hop"], info["hops"], work / f"c{index}-{variant}", tools)
        fed = [value for start, end in built.image["host_feed"] for value in samples[start:end]]
        cases.append({"name": f"network {index}, {variant}", "manifest": built.manifest, "loads": built.loads, "inputs": bound.pack(fed),
                      "results": info["hops"] * (len(model["classes"]) + 2), "short": 8 * STEP})
    return cases


def compare(target, seed, index, work, program):
    rows = []
    cases = [Program(index).case(index, target)] if isinstance(index, str) else cases_of(target, seed, index, work)
    for number, case in enumerate(cases):
        steps = simulate(case)
        found = rtl(program, case, steps, work / f"r{index}-{number}".replace("/", "-"))
        wrong = next((mine for mine, other in zip(steps, found) if mine != other), None)
        rows.append({"case": case["name"], "retired": steps[-1][0], "cycles": steps[-1][1] + 1, "hash": steps[-1][2],
                     "equal": steps == found, "first_difference": wrong and wrong[0]})
    return rows


def noticed(cases, fault):
    """Number of images that show this error."""
    clock, count = changed(fault), 0
    for case in cases:
        try:
            good = [step for step in simulate(case) if step[0] <= case["short"]]
            count += simulate(case, clock)[:len(good)] != good
        except (ValueError, IndexError):
            count += 1
    return count


def main():
    cli = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    cli.add_argument("--hardware", type=Path, default=HARDWARE)
    cli.add_argument("--target", default=v2_target.DEFAULT, choices=bound.TARGETS)
    cli.add_argument("--networks", type=int, default=24)
    cli.add_argument("--programs", type=int, default=400)
    cli.add_argument("--seed", type=int, default=SEED)
    cli.add_argument("--jobs", type=int, default=6)
    cli.add_argument("--trial", action="store_true", help="no receipt")
    args = cli.parse_args()
    started, run_id = time.perf_counter(), datetime.now(timezone.utc).strftime("v2-timed-rtl-%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    with tempfile.TemporaryDirectory(prefix="v2-timed-") as temp:
        work = Path(temp)
        shutil.copytree(bound.lower_v2.bound_tools(bound.locked(args.target)[1])[0].parent, work / args.target)
        (work / "rtl").mkdir()
        program = build_bench(work / "rtl", args.target, args.hardware)
        programs = [f"{args.seed}/{number}" for number in range(args.programs)]
        indexes = [-1, *range(args.networks), *programs]
        with ProcessPoolExecutor(args.jobs) as pool:
            jobs = [pool.submit(compare, args.target, args.seed, index, work, program) for index in indexes]
            rows = [row for job in jobs for row in job.result()]
            few = random.Random(args.seed).sample(range(args.networks), min(5, args.networks))
            (work / "few").mkdir()
            shutil.copytree(work / args.target, work / "few" / args.target)
            cases = [case for index in few for case in cases_of(args.target, args.seed, index, work / "few")]
            cases += [Program(index).case(index, args.target) for index in programs]
            jobs = {fault: pool.submit(noticed, cases, fault) for fault in FAULTS}
            faults = {fault: job.result() for fault, job in jobs.items()}
    wrong = [row for row in rows if not row["equal"]]
    missed = [fault for fault, count in faults.items() if not count]
    report = {"run_id": run_id, "exit": int(bool(wrong or missed)), "evidence_level": "SIM", "target": args.target, "seed": args.seed,
              "images": len(rows), "retirements": sum(row["retired"] for row in rows), "cycles": sum(row["cycles"] for row in rows),
              "clock_sha256": sha(SOURCE.read_bytes()), "bench_sha256": sha(BENCH.read_bytes()), "runner_sha256": sha(Path(__file__).read_bytes()),
              "differences": wrong, "planted_errors_noticed": faults, "cases": rows}
    for row in wrong:
        print("DIFFERS", row)
    print(f"{len(rows)} images, {report['retirements']} retirements, {report['cycles']} cycles, {len(wrong)} images differ; "
          f"planted errors {faults}; {time.perf_counter() - started:.0f} s")
    if not args.trial:
        folder = ROOT / "evidence" / run_id
        folder.mkdir()
        (folder / "receipt.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        print(folder)
    return report["exit"]


if __name__ == "__main__":
    sys.exit(main())
