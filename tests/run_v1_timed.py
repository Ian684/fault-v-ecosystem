"""The clocked FaultSim (packages/fault-sim/v1_timed.py) against the pinned v1 RTL, retirement by retirement.

Random programs use the CPU, the DMA, the DOT4 engine, the UART and the GPIO pins at the same time. The four frozen
networks are compiled for the DOT4 engine and run with their recorded window. For every retirement the RTL bench folds
cycle, pc, instruction, destination and value into a hash; the simulator does the same. Equal hashes mean equal cycles
and values from the first instruction to the halt. The halt cause and address, the UART bytes and the requests of both
engines are compared as well. At the end of a random program the CPU reads all memory that the jobs could write.

Then known errors are put into the simulator. The run fails unless the random programs expose each of them.

  wsl -d Ubuntu-D -u anton --cd /mnt/e/Codex/fault-v-ecosystem --exec python3 -B tests/run_v1_timed.py
      [--programs 120] [--seed N] [--jobs 4] [--trial]       about 1 minute
      --networks [--jobs 4] [--trial]                        the four networks, about 2 minutes
      --faultos [--trial]                                    the FaultOS application of `fv os build`, about 1 minute
"""
import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import random
from struct import unpack
import subprocess
import sys
import tempfile
import time
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests"), *(str(ROOT / "packages" / name) for name in
                                                 ("fault-sim", "fault-sdk", "fault-cc", "fault-nn"))]
from audit_v1_timed import FAULTS, model  # noqa: E402
from fv import hardware_blob, load_profile  # noqa: E402
from isa_cases import branch, imm, jump, load_value, reg, store  # noqa: E402
from run_scenario_b_gpio import tune_window  # noqa: E402
from soc import LabInput, boot_words  # noqa: E402

HARDWARE = Path("/mnt/e/Codex/Fault_V2_Diamond/fault-v")
BENCH = ROOT / "tests/rtl/tb_v1_timed.sv"
CLKS = 16                       # clocks per UART bit in the bench
IMEM_WORDS = 4096
STEP = 4096                     # retirements between two printed hashes
SEED = 20261223
MASK64 = (1 << 64) - 1
PROFILE, LOCK = load_profile("fv1-asic-core")
MMIO = PROFILE["mmio"]
NETWORKS = ("kws10_primary_flat", "kws10_gap", "pu3_flat", "pu3_gap")           # the longest first
ONNX = ROOT / "evidence/k8-scenario-b-onnx-20261207T123622Z-da4c8ddb"
HOST = "k3-cc-native-20261204T094530Z-81baa670"     # the answers of the independent reference
MODEL_FIT = "k4-os-model-fit-20261204T100125Z-30784f6b"     # the two trained classifiers of the FaultOS application

# Random programs. x1 and x2 point to 768 bytes of DMEM and of scratch: one third for each engine and one for the CPU.
DMEM, SCRATCH, IO = 0x10000000, 0x10010000, 0x20000000
THIRD = 256
AREA = {"dma": 0, "accelerator": THIRD, "cpu": 2 * THIRD}
WORDS = 3 * THIRD // 4
ONE, TEMP, POINTER, POLL, COUNTER, OTHER = 4, 5, 6, 7, 8, 9
DATA = range(10, 18)
JOB = {name: MMIO["job_offsets"][name] for name in MMIO["job_offsets"]}
ENGINE = {"dma": MMIO["dma_base"] - IO, "accelerator": MMIO["accelerator_base"] - IO}
EBREAK, ECALL, FENCE, NOP = 0x00100073, 0x00000073, 0x0FF0000F, 0x00000013


class Program:
    """One random program. `risky` programs also touch busy regions and registers, so many of them end in a fault."""

    def __init__(self, seed):
        self.rng = rng = random.Random(seed)
        self.risky = rng.random() < 0.35
        self.sent = 0
        self.known = {engine: {} for engine in ENGINE}      # register values that a job left behind
        code = [*load_value(1, DMEM), *load_value(2, SCRATCH), *load_value(3, IO), imm(0x13, ONE, 0, 0, 1)]
        for register in DATA:
            code += load_value(register, rng.getrandbits(32))
        code += self.fill()
        for _ in range(rng.randrange(60, 160)):
            code += self.item()
        for engine in ENGINE:
            code += self.wait(engine)
        self.words = code + self.read_back() + self.end()
        if len(self.words) > IMEM_WORDS:
            raise ValueError("random program does not fit")

    def fill(self):
        """Pseudo-random words in both windows (xorshift32)."""
        x, t = DATA[0], TEMP
        body = [imm(0x13, t, 1, x, 13), reg(0x33, x, 4, x, t), imm(0x13, t, 5, x, 17), reg(0x33, x, 4, x, t),
                imm(0x13, t, 1, x, 5), reg(0x33, x, 4, x, t), store(2, POINTER, x, 0), store(2, OTHER, t, 0),
                imm(0x13, POINTER, 0, POINTER, 4), imm(0x13, OTHER, 0, OTHER, 4), imm(0x13, COUNTER, 0, COUNTER, -1)]
        return [reg(0x33, POINTER, 0, 1, 0), reg(0x33, OTHER, 0, 2, 0), imm(0x13, COUNTER, 0, 0, WORDS), *body,
                branch(1, COUNTER, 0, -4 * len(body))]

    def read_back(self):
        code = []
        for base in (1, 2):
            loop = [imm(0x03, DATA[1], 2, POINTER, 0), imm(0x13, POINTER, 0, POINTER, 4), imm(0x13, COUNTER, 0, COUNTER, -1)]
            code += [reg(0x33, POINTER, 0, base, 0), imm(0x13, COUNTER, 0, 0, WORDS), *loop,
                     branch(1, COUNTER, 0, -4 * len(loop))]
        return code

    def wild(self):
        """A word with random fields. No legal jump, branch or memory access: those are in simple()."""
        while True:
            word = self.rng.getrandbits(25) << 7 | self.rng.choice(
                (0x03, 0x0B, 0x0F, 0x13, 0x17, 0x23, 0x33, 0x37, 0x63, 0x67, 0x73, self.rng.getrandbits(7)))
            legal = {0x03: (0, 1, 2, 4, 5), 0x23: (0, 1, 2), 0x63: (0, 1, 4, 5, 6, 7), 0x67: (0,), 0x6F: range(8)}
            if (word >> 12 & 7) not in legal.get(word & 127, ()):
                return word

    def end(self):
        rng = self.rng
        if rng.random() < 0.3:
            return [*(self.wild() for _ in range(6)), EBREAK]
        return rng.choices(([EBREAK], [ECALL], [0xFFFFFFFF], [imm(0x03, 10, 2, 1, 2)], [store(1, 1, 10, 1)],
                            [*load_value(TEMP, 0x30000000), imm(0x03, 10, 2, TEMP, 0)], [store(0, 3, 10, MMIO["gpio_out"] - IO)],
                            [imm(0x03, 10, 2, 3, MMIO["uart_data"] - IO)], [store(2, 3, 10, MMIO["gpio_in"] - IO)],
                            [store(2, 3, 10, ENGINE["dma"] + JOB["status"])], [imm(0x67, 0, 0, 0, 2)],
                            [*load_value(TEMP, 4 * IMEM_WORDS), imm(0x67, 0, 0, TEMP, 0)], [jump(0, 4 * 40)],
                            [store(2, 3, 3, ENGINE["accelerator"] + JOB["control"])]),
                           weights=(12, 2, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1))[0]

    def address(self, size):
        """(base register, offset) of a CPU access."""
        rng = self.rng
        area = rng.choice(tuple(AREA.values())) if self.risky and rng.random() < 0.04 else AREA["cpu"]
        return rng.choice((1, 2)), area + rng.randrange(THIRD // size) * size

    def simple(self):
        """One instruction without a branch."""
        rng = self.rng
        kind = rng.choices(("reg", "imm", "custom", "load", "store", "job", "pins", "status", "fence"),
                           weights=(4, 4, 5, 9, 7, 4, 2, 2, 2))[0]
        rd, a, b = rng.choices(DATA, k=3)
        f3 = rng.randrange(8)
        if kind == "reg":
            return reg(0x33, rd, f3, a, b, 32 * (f3 in (0, 5) and rng.randrange(2)))
        if kind == "imm":
            shift = rng.randrange(32) | 0x400 * (f3 == 5 and rng.randrange(2))
            return imm(0x13, rd, f3, a, shift if f3 in (1, 5) else rng.randrange(-2048, 2048))
        if kind == "custom":
            index = rng.randrange(12)
            return reg(0x0B, rd, index if index < 4 else index - 4, a, b, int(index >= 4))
        if kind == "load":
            f3, size = rng.choice(((0, 1), (1, 2), (2, 4), (2, 4), (2, 4), (4, 1), (5, 2)))
            base, offset = self.address(size)
            return imm(0x03, rd, f3, base, offset)
        if kind == "store":
            f3 = rng.choice((0, 1, 2, 2, 2))
            base, offset = self.address(1 << f3)
            return store(f3, base, a, offset)
        if kind == "job":
            return imm(0x03, rd, 2, 3, ENGINE[rng.choice(tuple(ENGINE))] + rng.choice(tuple(JOB.values())))
        if kind == "pins":
            if rng.randrange(2):
                return store(2, 3, a, MMIO["gpio_out"] - IO)
            return imm(0x03, rd, 2, 3, MMIO[rng.choice(("gpio_out", "gpio_in", "uart_status"))] - IO)
        if kind == "status":
            offset = MMIO["program_status"] - IO
            return store(2, 3, a, offset) if rng.randrange(2) else imm(0x03, rd, 2, 3, offset)
        return FENCE if rng.randrange(2) else NOP

    def item(self):
        rng = self.rng
        kind = rng.choices(("simple", "job", "loop", "skip", "uart", "own", "clear"), weights=(60, 24, 6, 8, 2, 4, 2))[0]
        if kind == "simple":
            return [self.simple()]
        if kind == "job":
            return self.job(rng.choice(tuple(ENGINE)))
        if kind == "loop":
            body = [self.simple() for _ in range(rng.randrange(1, 6))]
            return [imm(0x13, COUNTER, 0, 0, rng.randrange(2, 7)), *body, imm(0x13, COUNTER, 0, COUNTER, -1),
                    branch(1, COUNTER, 0, -4 * (len(body) + 1))]
        if kind == "skip":
            body = [self.simple() for _ in range(rng.randrange(1, 4))]
            over = 4 * (len(body) + 1)
            jumps = [jump(rng.choice((0, TEMP)), over)] if rng.random() < 0.2 else [
                branch(rng.choice((0, 1, 4, 5, 6, 7)), rng.choice(DATA), rng.choice(DATA), over)]
            return jumps + body
        if kind == "uart":
            if self.sent == 4:
                return []
            self.sent += 1
            return [store(2, 3, rng.choice(DATA), MMIO["uart_data"] - IO)]
        if kind == "clear":
            engine = rng.choice(tuple(ENGINE))
            return [*self.wait(engine), imm(0x13, TEMP, 0, 0, MMIO["job_control"]["clear"]),
                    store(2, 3, TEMP, ENGINE[engine] + JOB["control"])]
        # The CPU works in the areas of the engines as soon as the last job is over.
        code = [word for engine in rng.sample(tuple(ENGINE), 2) for word in self.wait(engine)]
        for _ in range(rng.randrange(1, 5)):
            offset = rng.randrange(2 * THIRD // 4) * 4
            code.append(store(2, rng.choice((1, 2)), rng.choice(DATA), offset) if rng.randrange(2)
                        else imm(0x03, rng.choice(DATA), 2, rng.choice((1, 2)), offset))
        return code

    def wait(self, engine):
        """Poll STATUS until the engine is not busy, with a loop of random length."""
        padding = [self.rng.choice((NOP, FENCE)) for _ in range(self.rng.choice((0, 0, 1, 2, 3)))]
        loop = [imm(0x03, POLL, 2, 3, ENGINE[engine] + JOB["status"]), imm(0x13, POLL, 7, POLL, 1), *padding]
        return [*loop, branch(1, POLL, 0, -4 * len(loop))]

    def job(self, engine):
        rng = self.rng
        count = rng.choice((1, 2, 3, rng.randrange(1, 65), rng.randrange(1, 65), 64))
        foreign = rng.random() < 0.15                       # the area of the other engine: refused while that one is busy

        def place(words):
            area = AREA["dma" if (engine == "dma") != foreign else "accelerator"]
            return rng.choice((DMEM, SCRATCH)) + area + 4 * rng.randrange(THIRD // 4 - words + 1)
        length = count if engine == "dma" else 1
        for _ in range(8):                                  # mostly a destination outside the sources
            values = {"src_a": place(count), "dst": place(length), "count": count}
            if engine == "accelerator":
                values["src_b"] = place(count)
            if not any(values[name] < values["dst"] + 4 * length and values["dst"] < values[name] + 4 * count
                       for name in ("src_a", "src_b") if name in values):
                break
        if rng.random() < 0.12:
            name, value = rng.choice((("count", rng.choice((0, 1025, 1 << 30, MASK64 >> 32))), ("src_a", values["src_a"] | rng.randrange(1, 4)),
                                      ("dst", DMEM + 0x3FFC + 4 * rng.randrange(2)), ("src_a", SCRATCH + 0x1004 - 4 * count),
                                      ("dst", values["src_a"]), ("dst", 0xFFFFFFFC), ("src_a", IO)))
            values[name] = value
        code = [] if self.risky and rng.random() < 0.05 else self.wait(engine)
        for name in rng.sample(tuple(values), len(values)):
            if self.known[engine].get(name) == values[name] and rng.random() < 0.7:
                continue
            self.known[engine][name] = values[name]
            code += [*load_value(TEMP, values[name]), store(2, 3, TEMP, ENGINE[engine] + JOB[name])]
        return [*code, store(2, 3, ONE, ENGINE[engine] + JOB["control"])]


def simulate(words, *, fault=None, lab_input=b"", limit=200_000, step=STEP):
    """One run on the clocked FaultSim, described like the end of a run in the bench."""
    timed = model(fault)
    bus = timed.TimedBus(PROFILE, uart_clocks_per_bit=CLKS, trace_jobs=False)
    if lab_input:
        bus.gpio_input = LabInput(lab_input)
    starts, requests, value, count, last, steps = Counter(), Counter(), 0xCBF29CE484222325, 0, 0, []
    begin = bus.start

    def start(engine):
        begin(engine)
        status = bus.jobs[engine]["status"]
        starts[f"{engine} cause {status >> 8}" if status >> 8 else engine] += 1
        if status & 1:
            starts["both engines at once"] += len(bus.running) == 2
            requests[engine] += 2 * bus.jobs[engine]["count"] + (engine == "accelerator")
    bus.start = start

    def retire(cycle, commit):
        nonlocal value, count, last
        for word in (cycle, *commit[:4]):
            value = (value ^ word) * 0x100000001B3 & MASK64
        count, last = count + 1, cycle
        if count % step == 0:
            steps.append([count, cycle, value])
    image = b"".join(word.to_bytes(4, "little") for word in words)
    _, halt = timed.run(boot_words(image, PROFILE), bus, max_steps=limit, retire=retire)
    return {"retired": count, "cycles": last, "hash": f"{value:016x}", "cause": halt[0], "pc": halt[1], "address": halt[2],
            "program_status": bus.output.get("program_status", 0) & 3, "gpio": bus.output.get("gpio_out", 0),
            "uart": bytes(bus.uart).hex(), "requests": None if bus.running else [requests["dma"], requests["accelerator"]],
            "windows": timed.windows(bus.marks), "steps": steps, "jobs": dict(starts), "port_wait": bus.port_wait,
            "busy": sum(bus.busy_cycles.values())}


def build_bench(folder):
    """The pinned RTL and the bench as one Verilator program."""
    keys = sorted(key for key in LOCK["source_sha256"] if key.startswith("final/design/rtl/")) + ["final/design/macros/model.v"]
    hashes = {}
    for key in keys:
        data = hardware_blob(HARDWARE, PROFILE["hardware_commit"], key)
        hashes[key] = sha256(data).hexdigest()
        if LOCK["source_sha256"].get(key, hashes[key]) != hashes[key]:
            raise ValueError(f"RTL identity mismatch: {key}")
        (folder / Path(key).name).write_bytes(data)
    (folder / BENCH.name).write_bytes(BENCH.read_bytes())
    packages = ["fault_v_pkg.sv", "a_stream_pkg.sv"]
    units = [*packages, *(Path(key).name for key in keys if Path(key).name not in packages), BENCH.name]
    done = subprocess.run(["verilator", "--binary", "--timing", "-O3", "-Wno-fatal", "--x-initial", "unique", "--build-jobs", "1",
                           "-CFLAGS", "-O2", "--top-module", BENCH.stem, *units], cwd=folder, capture_output=True, text=True, timeout=600)
    if done.returncode:
        raise ValueError(f"Verilator build failed: {done.stderr[-2000:]}")
    version = subprocess.run(["verilator", "--version"], capture_output=True, text=True, check=True).stdout.strip()
    return folder / "obj_dir" / f"V{BENCH.stem}", hashes, version


def run_bench(program, folder, words, *, uart_bytes, clocks, lab_input=b"", boots=1, step=STEP, timeout=1200):
    """Boot the image over the UART pins. Returns the raw lines and one record per boot."""
    from uart_boot import encode_packet
    folder.mkdir()
    packet = encode_packet(b"".join(word.to_bytes(4, "little") for word in words), PROFILE)
    for name, data in (("packet.hex", packet), ("gpio_payload.hex", lab_input)):
        (folder / name).write_text("".join(f"{byte:02x}\n" for byte in data), encoding="ascii")
    seed = int(sha256(packet).hexdigest()[:7], 16) + 1              # registers and memories start with random bits
    done = subprocess.run([program, f"+packet={len(packet)}", f"+gpio={len(lab_input)}", f"+uart={uart_bytes}",
                           f"+boots={boots}", f"+step={step}", f"+clocks={clocks}",
                           "+verilator+rand+reset+2", f"+verilator+seed+{seed}"],
                          cwd=folder, capture_output=True, text=True, timeout=timeout)
    lines = [line for line in done.stdout.splitlines() if line.startswith("FV_") or "Fatal" in line or "Error" in line]
    if done.returncode or lines[-1:] != ["FV_TIMED_DONE"]:
        raise ValueError(f"the bench did not finish: {(lines or [done.stderr[-300:]])[-1]}")
    records, uart, marks, steps = [], "", [], []
    for line in lines[:-1]:
        word, _, *rest = line.split()
        if word == "FV_UART":
            uart += rest[0]
        elif word == "FV_MARK":
            marks.append((int(rest[0]), int(rest[1])))
        elif word == "FV_STEP":
            steps.append([int(rest[0]), int(rest[1]), int(rest[2], 16)])
        elif word == "FV_END":
            status = int(rest[3], 16)
            records.append({"retired": int(rest[0]), "cycles": int(rest[1]), "hash": rest[2], "cause": status >> 9,
                            "pc": int(rest[4], 16), "address": int(rest[5], 16), "program_status": status & 3,
                            "gpio": int(rest[6], 16), "uart": uart, "requests": [int(rest[7]), int(rest[8])],
                            "windows": model().windows(marks), "steps": steps})
            uart, marks, steps = "", [], []
        else:
            raise ValueError(f"unexpected line: {line}")
    if len(records) != boots:
        raise ValueError("a boot is missing")
    return lines, records


def differences(expected, records):
    """Names of the observations that differ, with the first differing block of retirements."""
    found = []
    for boot, record in enumerate(records):
        for name, value in record.items():
            if expected[name] is None or expected[name] == value:       # None: a job was still running at the halt
                continue
            if name == "steps":
                at = next((i for i, pair in enumerate(zip(expected[name], value)) if pair[0] != pair[1]), None)
                value = f"first at {None if at is None else (expected[name][at], value[at])}"
                found.append(f"boot {boot}: steps {value}")
            else:
                found.append(f"boot {boot}: {name} {expected[name]} != {value}")
    return found


def compare_random(work):
    seed, program, folder = work
    case = Program(seed)
    expected = simulate(case.words)
    options = {"uart_bytes": len(expected["uart"]) // 2, "clocks": 2 * expected["cycles"] + 20000}
    try:
        lines, records = run_bench(program, Path(folder) / f"p{seed}", case.words, **options)
        found = differences(expected, records)
    except ValueError as error:
        lines, records, found = [], [], [str(error)]
    if found and records:           # name the first retirement that differs
        single = simulate(case.words, step=1)
        _, exact = run_bench(program, Path(folder) / f"p{seed}s", case.words, step=1, **options)
        at = next((i for i, pair in enumerate(zip(single["steps"], exact[0]["steps"])) if pair[0] != pair[1]), None)
        if at is not None:
            found.append(f"first different retirement {at + 1}: cycle {single['steps'][at][1]} != {exact[0]['steps'][at][1]}")
    expected.pop("steps")
    return {"seed": seed, "words": len(case.words), "risky": case.risky, **expected, "differences": found}, lines


def fault_noticed(work):
    """How many of the given programs behave differently with a planted error; stops after three."""
    fault, rows = work
    noticed = tried = 0
    for seed, good in rows:
        tried += 1
        try:
            noticed += simulate(Program(seed).words, fault=fault)["hash"] != good
        except Exception:
            noticed += 1
        if noticed == 3:
            break
    return {"error": fault, "programs_tried": tried, "programs_that_differ": noticed}


def compile_network(work):
    """The public compiler with the engine backend. Returns the image and the bytes for the GPIO lab input."""
    name, folder = work
    app, window = Path(folder) / name, Path(folder) / f"{name}.int8"
    window.write_bytes(tune_window(name))
    subprocess.run([sys.executable, "-B", ROOT / "fv.py", "cc", "compile", ONNX / name / "model.onnx", "--target", "fv1-asic-core",
                    "--mode", "full", "--backend", "engine", "--input", window, "--out", app],
                   check=True, capture_output=True, timeout=300)
    from firmware import inspect
    raw = (app / "firmware.fvp").read_bytes()
    _, rom = inspect(raw, PROFILE, LOCK)
    return [int.from_bytes(rom[i:i + 4], "little") for i in range(0, len(rom), 4)], (app / "gpio-input.bin").read_bytes(), raw


def network_part(work):
    """One of the two runs of a network: the simulator, or two boots of the RTL bench."""
    part, name, words, lab_input, uart_bytes, program, folder = work
    if part == "model":
        return simulate(words, lab_input=lab_input, limit=1 << 27, step=65536)
    return run_bench(program, Path(folder) / f"rtl-{name}", words, uart_bytes=uart_bytes, clocks=100_000_000,
                     lab_input=lab_input, boots=2, step=65536)


def compare_networks(pool, program, folder, out):
    answers = json.loads((ROOT / "evidence" / HOST / "receipt.json").read_bytes())["models"]
    images = dict(zip(NETWORKS, pool.map(compile_network, [(name, out) for name in NETWORKS])))
    parts = [(part, name, *images[name][:2], 4 * len(answers[name]["cases"][0]["logits"]) + 2, program, folder)
             for part in ("rtl", "model") for name in NETWORKS]
    done = list(pool.map(network_part, parts))
    rows = {}
    for name, (lines, records), expected in zip(NETWORKS, done, done[len(NETWORKS):]):
        found = differences(expected, records)
        case = answers[name]["cases"][0]
        sent = bytes.fromhex(records[0]["uart"])
        *logits, winner = unpack(f"<{len(case['logits'])}iB", sent[:-1])
        if (logits, winner, sent[-1:]) != (case["logits"], case["class"], b"N"):
            found.append("the answer differs from the independent reference")
        window = (out / name / "gpio-input.bin").read_bytes()[-case["samples"]:]
        if sha256(window).hexdigest() != case["input_sha256"]:
            found.append("the window is not the one of the independent reference")
        (out / f"{name}.rtl.txt").write_text("\n".join(lines) + "\n", encoding="ascii")
        steps = expected.pop("steps")
        rows[name] = {"package_sha256": sha256(images[name][2]).hexdigest(), "boots": len(records), **expected,
                      "hashes_compared": len(records) * (len(steps) + 1), "logits": logits, "class": winner, "differences": found}
    return rows


def compare_faultos(pool, program, folder, out):
    """Two classifiers and a third task on one scheduler. The application compares every logit with the answers of the host."""
    app = Path(folder) / "faultos"
    subprocess.run([sys.executable, "-B", ROOT / "fv.py", "os", "build", "--target", "fv1-asic-core", "--models",
                    ROOT / "evidence" / MODEL_FIT / "receipt.json", "--output-dir", app], check=True, capture_output=True, timeout=300)
    from firmware import inspect
    raw = (app / "firmware.fvp").read_bytes()
    _, rom = inspect(raw, PROFILE, LOCK)
    words = [int.from_bytes(rom[i:i + 4], "little") for i in range(0, len(rom), 4)]
    (lines, records), expected = pool.map(network_part, [(part, "faultos", words, b"", 1, program, folder) for part in ("rtl", "model")])
    found = differences(expected, records)
    if (records[0]["uart"], records[0]["program_status"], records[0]["gpio"], records[0]["cause"]) != (b"I".hex(), 1, 7, 9):
        found.append("the application reports an error")
    (out / "faultos.rtl.txt").write_text("\n".join(lines) + "\n", encoding="ascii")
    (out / "firmware.fvp").write_bytes(raw)
    steps = expected.pop("steps")
    return {"package_sha256": sha256(raw).hexdigest(), "boots": len(records), **expected,
            "hashes_compared": len(records) * (len(steps) + 1), "differences": found}


def compare_programs(pool, program, folder, out, seeds):
    runs = list(pool.map(compare_random, [(seed, program, folder) for seed in seeds]))
    rows = [row for row, _ in runs]
    good = [(row["seed"], row["hash"]) for row in rows]
    errors = list(pool.map(fault_noticed, [(fault, good) for fault in FAULTS]))
    (out / "programs.json").write_text(json.dumps(rows, indent=0) + "\n", encoding="utf-8")
    (out / "programs.rtl.txt").write_text("".join(f"# seed {row['seed']}\n" + "\n".join(lines) + "\n" for row, lines in runs),
                                          encoding="ascii")
    jobs = Counter()
    for row in rows:
        jobs.update(row["jobs"])
    wrong = {row["seed"]: row["differences"] for row in rows if row["differences"]}
    blind = [row["error"] for row in errors if not row["programs_that_differ"]]
    return {"programs": len(rows), "first_seed": seeds[0], "retirements": sum(row["retired"] for row in rows),
            "cycles": sum(row["cycles"] for row in rows), "engine_busy_cycles": sum(row["busy"] for row in rows),
            "cpu_cycles_lost_at_the_port": sum(row["port_wait"] for row in rows), "jobs": dict(sorted(jobs.items())),
            "halt_causes": dict(sorted(Counter(str(row["cause"]) for row in rows).items())),
            "programs_that_differ": wrong, "planted_errors": errors, "planted_errors_not_noticed": blind}, bool(wrong or blind)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--programs", type=int, default=120)
    parser.add_argument("--seed", type=int, default=SEED)
    programs = parser.add_mutually_exclusive_group()
    programs.add_argument("--networks", action="store_true", help="the four frozen networks instead of random programs")
    programs.add_argument("--faultos", action="store_true", help="the FaultOS application instead of random programs")
    parser.add_argument("--jobs", type=int, default=4)
    parser.add_argument("--trial", action="store_true", help="keep no evidence")
    args = parser.parse_args()
    started = time.monotonic()
    with tempfile.TemporaryDirectory(prefix="run-v1-timed-") as tmp:
        run_id = datetime.now(timezone.utc).strftime(f"v1-timed-rtl-%Y%m%dT%H%M%SZ-{uuid4().hex[:8]}")
        out = (Path(tmp) if args.trial else ROOT / "evidence") / run_id
        out.mkdir()
        result = {"run_id": run_id, "exit": 1, "evidence_level": "SIM", "hardware_commit": PROFILE["hardware_commit"],
                  "contract_sha256": LOCK["contract_sha256"], "uart_clocks_per_bit": CLKS,
                  "boundary": "FaultSim with a clock against the pinned v1 RTL in Verilator: ASIC pins, CPU, engines, functional SRAM"}
        try:
            build = Path(tmp) / "rtl"
            build.mkdir()
            program, result["rtl_sha256"], result["rtl_tool"] = build_bench(build)
            print(f"bench built after {time.monotonic() - started:.0f} s", flush=True)
            with ProcessPoolExecutor(args.jobs) as pool:
                if args.networks:
                    result["networks"] = compare_networks(pool, program, tmp, out)
                    failed = any(row["differences"] for row in result["networks"].values())
                elif args.faultos:
                    result["faultos"] = compare_faultos(pool, program, tmp, out)
                    failed = bool(result["faultos"]["differences"])
                else:
                    found, failed = compare_programs(pool, program, tmp, out, range(args.seed * 1000, args.seed * 1000 + args.programs))
                    result.update(found)
            result["exit"] = int(failed)
        except Exception as error:
            result["error"] = f"{type(error).__name__}: {error}"
            raise
        finally:
            result["seconds"] = round(time.monotonic() - started, 1)
            sources = [Path(__file__).resolve(), BENCH, *(ROOT / "tests" / name for name in ("audit_v1_timed.py", "isa_cases.py")),
                       *(ROOT / "packages/fault-sim" / name for name in ("v1_timed.py", "v1_cycles.py", "soc.py", "core.py", "bus.py", "custom.py")),
                       *(ROOT / "packages/fault-cc" / name for name in ("deploy.py", "native.py", "native_engine.c", "native_onnx.py")),
                       *(ROOT / "packages/fault-nn" / name for name in ("fault_nn_v1.c", "fault_nn_v1.h", "fault_nn.c", "fault_nn.h")),
                       *(ROOT / "packages/fault-os" / name for name in ("build_app.py", "fault_os.c", "fault_os.h", "fault_os_job.c",
                                                                        "fault_os_job.h")),
                       ROOT / "packages/fault-sdk/fault_v_job.h", ROOT / "examples/cooperative-runtime/inference.c"]
            result["software_sha256"] = {p.relative_to(ROOT).as_posix(): sha256(p.read_bytes()).hexdigest() for p in sources}
            result["files_sha256"] = {p.relative_to(out).as_posix(): sha256(p.read_bytes()).hexdigest()
                                      for p in sorted(out.rglob("*")) if p.is_file()}
            (out / "receipt.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
        shown = {key: value for key, value in result.items() if key not in ("files_sha256", "software_sha256", "rtl_sha256")}
        print(json.dumps(shown, indent=1))
        return result["exit"]


if __name__ == "__main__":
    sys.exit(main())
