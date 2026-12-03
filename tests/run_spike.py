"""Compare seeded standard RV32I architectural commits with a pinned Spike build."""
import argparse
from datetime import datetime, timezone
import gzip
import json
from pathlib import Path
import random
import re
import shutil
import sys
from uuid import uuid4

from isa_cases import branch, imm, jump, load_value, reg, store
from run_rtl import ROOT, execute, sha
from run_sdk_smoke import module_at

BASE = 0x80000000
DATA = BASE + 0x4000
SEED = 0x465632
LIMIT = 105_000
SPIKE_COMMIT = "5d6a5a45bbd7f1065737ae48fda93f6a7dbf8381"
SOFTFLOAT_COMMIT = "afdc157e71f0d97508301ac0965defead49c679b"
COMMIT = re.compile(r"^core\s+0:\s+\d+\s+0x([0-9a-f]+)\s+\(0x([0-9a-f]+)\)(.*)$")
UPDATE = re.compile(r"^x(\d+)\s+0x([0-9a-f]+)(?:\s+|$)")
MEM = re.compile(r"^mem\s+0x([0-9a-f]+)(?:\s+0x([0-9a-f]+))?$")


def program(seed):
    randomizer = random.Random(seed)
    setup = load_value(31, DATA)
    for rd in range(1, 31):
        setup.extend(load_value(rd, randomizer.getrandbits(32)))
    for i in range(16):
        setup.append(store(2, 31, i + 1, i * 4))
    body = []
    registers = tuple(range(31))
    for _ in range(1000):
        kind = randomizer.randrange(12)
        rd, a, b = randomizer.choices(registers, k=3)
        f3 = randomizer.randrange(8)
        if kind <= 3:
            f7 = 32 if f3 in (0,5) and randomizer.randrange(2) else 0
            body.append(reg(0x33, rd, f3, a, b, f7))
        elif kind <= 5:
            value = randomizer.randrange(-2048, 2048)
            if f3 in (1, 5):
                value = randomizer.randrange(32)
                if f3 == 5 and randomizer.randrange(2):
                    value |= 0x400
            body.append(imm(0x13, rd, f3, a, value))
        elif kind == 6:
            f3, size = randomizer.choice(((0,1),(1,2),(2,4),(4,1),(5,2)))
            body.append(imm(3, rd, f3, 31, randomizer.randrange(64//size)*size))
        elif kind == 7:
            f3 = randomizer.randrange(3)
            size = 1 << f3
            body.append(store(f3, 31, a, randomizer.randrange(64//size)*size))
        elif kind == 8:
            # Alternate same-register equality and unrelated signed/unsigned values.
            funct = randomizer.choice((0,1,4,5,6,7))
            body.extend([branch(funct, a, b, 8), imm(0x13, rd, 0, rd, 1)])
        elif kind == 9:
            body.extend([jump(rd, 8), imm(0x13, rd, 0, rd, 2)])
        elif kind == 10:
            body.extend([0x00000097, imm(0x67, rd, 0, 1, 13), imm(0x13, rd, 0, rd, 3)])
        else:
            body.append(0x0ff0000f)
    return setup + body + [jump(0, -len(body)*4)]


def parse(line):
    match = COMMIT.fullmatch(line.strip())
    if not match:
        return None
    pc, word = (int(match[i], 16) for i in (1,2))
    remainder = match[3].strip()
    rd, data = 0, 0
    reg_match = UPDATE.match(remainder)
    if reg_match:
        rd, data = int(reg_match[1]), int(reg_match[2], 16)
        remainder = remainder[reg_match.end():].strip()
    transaction = None
    if remainder:
        parts = MEM.fullmatch(remainder)
        if not parts:
            raise ValueError(f"unexpected Spike commit side effect at 0x{pc:08x}: {remainder}")
        address = int(parts[1], 16)
        transaction = ("read", address) if parts[2] is None else ("write", address, int(parts[2], 16))
    return (pc, word, rd, data, int(bool(rd))), transaction


def compare(words, trace):
    core = module_at("spike_core_model", ROOT/"packages/fault-sim/core.py")
    from bus import Ram

    class RecordedRam(Ram):
        event = None
        def read(self, addr, size=4):
            self.event = ("read", addr)
            return super().read(addr, size)
        def write(self, addr, value, size=4):
            self.event = ("write", addr, value)
            return super().write(addr, value, size)

    bus = RecordedRam(((DATA, DATA + 64),))
    machine = core.Machine(words, bus, BASE)
    count = 0
    op_counts = {}
    for line in trace:
        if not COMMIT.match(line):
            continue
        header = COMMIT.match(line)
        pc = int(header[1], 16)
        if not BASE <= pc < BASE + 4*len(words):
            if count:
                raise ValueError(f"retirement escaped workload at {count}: {line.strip()}")
            continue
        observed, observed_bus = parse(line)
        bus.event = None
        modeled = machine.step()
        if modeled != observed or bus.event != observed_bus:
            raise ValueError(f"first difference retirement={count}: expected={(modeled, bus.event)}, "
                             f"observed={(observed, observed_bus)}, machine_halt={machine.halt}")
        category = f"{observed[1] & 127:02x}"
        op_counts[category] = op_counts.get(category, 0) + 1
        count += 1
    if count < 100_000:
        raise ValueError(f"too few matched RV32I retirements: {count}")
    return count, op_counts


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--spike", required=True)
    parser.add_argument("--gcc-prefix", required=True)
    args = parser.parse_args()
    run_id = datetime.now(timezone.utc).strftime("k2-spike-%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    folder = ROOT/"evidence"/run_id
    folder.mkdir()
    words = program(SEED)
    (folder/"workload.S").write_text(".globl _start\n.text\n_start:\n"+
                                      "".join(f"    .word 0x{word:08x}\n" for word in words), encoding="ascii")
    (folder/"spike.ld").write_text(
        "ENTRY(_start)\nPHDRS { code PT_LOAD FLAGS(5); }\n"
        "SECTIONS { .text 0x80000000 : { *(.text) } :code }\n", encoding="ascii")
    result = {"run_id": run_id, "spike_commit": SPIKE_COMMIT, "softfloat_commit": SOFTFLOAT_COMMIT,
              "seed": SEED, "exit": 1, "evidence_level": "SIM",
              "boundary": "Standard RV32I on aligned RAM, compared PC, instruction, register writes and data transactions"}
    try:
        launcher = []
        if sys.platform == "win32":
            cwd = execute(["wsl", "-d", "Ubuntu-D", "--", "wslpath", "-a", folder.as_posix()],
                          folder, "wslpath").strip()
            launcher = ["wsl", "-d", "Ubuntu-D", "--cd", cwd, "--"]
        def run(argv, label):
            return execute([*launcher, *argv], folder, label)
        run(["sha256sum", args.spike], "spike-binary")
        run([args.gcc_prefix + "-gcc", "-march=rv32i", "-mabi=ilp32", "-nostdlib", "-mno-relax",
             "-Wl,-T,spike.ld,--no-relax", "workload.S", "-o", "workload.elf"], "gcc")
        run([args.gcc_prefix + "-objcopy", "-O", "binary", "-j", ".text", "workload.elf", "imem.bin"], "objcopy")
        if (folder/"imem.bin").read_bytes() != b"".join(word.to_bytes(4,"little") for word in words):
            raise ValueError("linked IMEM differs from the generated signal")
        run([args.spike, "--isa=rv32i_zicsr", "--priv=m", "--log-commits", "--log=spike.trace",
             f"--instructions={LIMIT}", "-m16", "workload.elf"], "spike")
        with (folder/"spike.trace").open(encoding="ascii") as trace:
            count, histogram = compare(words, trace)
        result.update(exit=0, compared_retirements=count, opcodes=histogram,
                      static_words=len(words), spike_instruction_limit=LIMIT)
    except (ValueError, OSError, RuntimeError) as error:
        result["error"] = str(error)
    trace_file = folder/"spike.trace"
    if trace_file.is_file():
        with trace_file.open("rb") as plain, (folder/"spike.trace.gz").open("wb") as compressed:
            with gzip.GzipFile(filename="",fileobj=compressed,mode="wb",mtime=0) as stream:
                shutil.copyfileobj(plain,stream)
    sources = [Path(__file__).resolve(), ROOT/"tests/isa_cases.py", ROOT/"packages/fault-sim/core.py",
               ROOT/"packages/fault-sim/bus.py", ROOT/"packages/fault-sim/custom.py"]
    result["software_sha256"] = {p.relative_to(ROOT).as_posix():sha(p.read_bytes()) for p in sources}
    result["files_sha256"] = {p.name:sha(p.read_bytes()) for p in folder.iterdir()
                             if p.is_file() and p.name != "spike.trace"}
    (folder/"receipt.json").write_text(json.dumps(result,indent=2)+"\n")
    print(json.dumps({k:v for k,v in result.items() if k not in {"files_sha256","software_sha256"}},indent=2))
    return result["exit"]


if __name__=="__main__":
    sys.exit(main())
