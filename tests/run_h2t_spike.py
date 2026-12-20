"""Differential of the H2T functional model (packages/fault-sim/h2t.py) against the pinned Spike build.

Scope (v2/spec/h2t_arch.md v0.3.1 §9, hardware f8e4b24): seeded random RV32IM + Zicsr programs with M/U switches,
CSR traffic, every synchronous exception the generator can reach and a static PMP layout, run on Spike with
`--isa=rv32im_zicsr_zicntr --priv=mu` (current Spike needs Zicntr named for
cycle/time/instret, which the spec's rv32im_zicsr includes as base counters; spec §9 says rv32im_zicsr). Compared per Spike event, in order: retirements (pc, instruction, privilege, rd
write, memory access, every CSR value Spike logs) and traps (cause, epc, tval).

Masked as the spec says: mcycle/cycle, time/mtime and mip are never read; mie stays 0 and no `wfi` is generated, so
no interrupt or stall can occur. misa and the vendor/arch/impl ids differ from Spike by definition and are not read.
mfvhalt is not in Spike: the model starts with halt_on_trap=False instead of executing `csrci 0x7C0, 1`.
The workload sits at 0x8000_0000 (Spike's debug module and bootrom occupy the H2T IMEM addresses); it is a model
check of the trap/CSR/PMP architecture, not of the H2T memory map.
"""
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
DATA = BASE + 0x8000
UNMAPPED = 0x90000000
SEED = 0x48325454
PASSES = 60
TOHOST = BASE + 0xC000                                       # Spike exits when 1 is written here
HANDLER = 128                                                  # word index of the trap handler
TRAPS = {"trap_instruction_address_misaligned": 0, "trap_instruction_access_fault": 1, "trap_illegal_instruction": 2,
         "trap_breakpoint": 3, "trap_load_address_misaligned": 4, "trap_load_access_fault": 5,
         "trap_store_address_misaligned": 6, "trap_store_access_fault": 7, "trap_user_ecall": 8,
         "trap_machine_ecall": 11}
COMMIT = re.compile(r"^core\s+0:\s+(\d)\s+0x([0-9a-f]+)\s+\(0x([0-9a-f]+)\)(.*)$")
EXCEPTION = re.compile(r"^core\s+0:\s+exception\s+(\w+),\s+epc\s+0x([0-9a-f]+)$")
TVAL = re.compile(r"^core\s+0:\s+tval\s+0x([0-9a-f]+)$")
# 0x7A5 tcontrol belongs to Spike's debug trigger module, which H2T does not have.
MASKED_CSRS = {0x344, 0xB00, 0xB80, 0xC00, 0xC80, 0xC01, 0xC81, 0x7A5}
# CSRs the generator touches. Writable ones exclude mtvec (the handler) and mie (no interrupts); read-only ones
# exclude misa and the ids, which differ from Spike by definition. mstatus and mcounteren are written only with
# csrrw of a legal value: the spec's WARL choices (MPP 01/10 keeps the old value; mcounteren has CY/TM/IR only)
# are legal but differ from Spike (MPP 01/10 -> U; more writable mcounteren bits), so they are left untested here.
# minstret/minstreth are only moved forward (read, add a small step, write back): Spike's --instructions limit
# counts instret, so a random write could end the run early or never.
WRITABLE = (0x340, 0x341, 0x343)
# mcause is WLRL ([31] and [3:0] kept); Spike keeps more bits, so only legal values are written.
WARL = {0x300: (0x00221888, (0, 0x1800)), 0x306: (0x7, (0,)), 0x342: (0x8000000F, (0,))}
READABLE = WRITABLE + (0x300, 0x306, 0x342, 0xB02, 0xB82, 0xF14, 0xC02, 0xC82, 0x3A0, 0x3B0, 0x3BF)
UNIMPLEMENTED = (0x7FF, 0x5C0, 0x105, 0x180)


def csr(f3, rd, rs1, address):
    return (address << 20) | (rs1 << 15) | (f3 << 12) | (rd << 7) | 0x73


def handler():
    """Save cause/epc/tval in x26..x28, skip the trapping instruction; an ecall from U returns to M."""
    return [csr(2, 26, 0, 0x342), csr(2, 27, 0, 0x341), csr(2, 28, 0, 0x343), imm(0x13, 27, 0, 27, 4),
            csr(1, 0, 27, 0x341), imm(0x13, 29, 0, 0, 8), branch(1, 26, 29, 16),
            *load_value(29, 0x1800), csr(2, 0, 29, 0x300), 0x30200073]


def program(seed):
    rng = random.Random(seed)
    setup = [*load_value(31, DATA)]
    for rd in range(1, 31):
        setup.extend(load_value(rd, rng.getrandbits(32)))
    for i in range(16):
        setup.append(store(2, 31, i + 1, i * 4))
    setup += [*load_value(30, BASE + HANDLER * 4), csr(1, 0, 30, 0x305),
              *load_value(30, 0x1800), csr(1, 0, 30, 0x300),                 # same mstatus in Spike and the model
              *load_value(30, 0x3FFFFFFF), csr(1, 0, 30, 0x3BF),              # PMP 15: NAPOT, all of memory
              *load_value(30, DATA >> 2), csr(1, 0, 30, 0x3B0),               # PMP 0: NA4 on DATA word 0
              *load_value(30, 0x10), csr(1, 0, 30, 0x3A0),                    # cfg 0: NA4, no permission
              *load_value(30, 0x1F << 24), csr(1, 0, 30, 0x3A3)]              # cfg 15: NAPOT, RWX
    setup.append(imm(0x13, 25, 0, 0, PASSES))
    if len(setup) + 1 > HANDLER:
        raise ValueError(f"setup ({len(setup)} words) overlaps the handler")
    head = setup + [jump(0, (HANDLER + len(handler()) - len(setup)) * 4)]
    head += [imm(0x13, 0, 0, 0, 0)] * (HANDLER - len(head))
    head += handler()
    body = []
    registers = tuple(range(1, 25))                               # x25 counts passes
    for _ in range(1500):
        kind = rng.randrange(20)
        rd, a, b = rng.choice(registers), rng.choice(registers), rng.choice(registers)
        f3 = rng.randrange(8)
        if kind <= 3:
            f7 = 32 if f3 in (0, 5) and rng.randrange(2) else 0
            body.append(reg(0x33, rd, f3, a, b, f7))
        elif kind <= 5:
            body.append(reg(0x33, rd, f3, a, b, 1))                           # MUL..REMU
        elif kind == 6:
            body.append(imm(0x13, rd, 0, a, rng.randrange(-2048, 2048)))
        elif kind == 7:
            f3 = rng.choice((0, 1, 2, 4, 5))
            base = rng.choice((31, 31, 31, 0))
            offset = rng.randrange(64) if base == 31 else 0
            if base == 0:
                body.extend(load_value(30, UNMAPPED))
                base = 30
            body.append(imm(3, rd, f3, base, offset))
        elif kind == 8:
            f3 = rng.randrange(3)
            body.append(store(f3, 31, a, rng.randrange(64)))
        elif kind == 9:
            body.extend([branch(rng.choice((0, 1, 4, 5, 6, 7)), a, b, rng.choice((8, 8, 8, 6))),
                         imm(0x13, rd, 0, rd, 1)])
        elif kind == 10:
            body.extend([jump(rd, rng.choice((8, 8, 6))), imm(0x13, rd, 0, rd, 2)])
        elif kind == 11:
            body.extend([0x00000017 | (rd << 7), imm(0x67, rd, 0, rd, rng.choice((12, 12, 14))), imm(0x13, rd, 0, rd, 3)])
        elif kind == 12:
            # fence.i (0x0000100F) is illegal on H2T but Spike 5d6a5a45 executes it without Zifencei in --isa; it is
            # covered by the H2 case fence-i-unsupported in tests/test_h2t_sim.py instead.
            body.append(rng.choice((0xFFFFFFFF, 0x00000000, 0x000000F3, 0x00000073, 0x00100073)))
        elif kind <= 15:
            address = rng.choice(READABLE + UNIMPLEMENTED) if kind == 13 else rng.choice(WRITABLE)
            if address in WRITABLE or address in UNIMPLEMENTED:
                op = rng.choice((1, 2, 3, 5, 6, 7))
                source = rng.randrange(32) if op >= 5 else rng.choice(registers + (0,))
            else:
                op, source = rng.choice((2, 3, 6, 7)), 0                   # read only: csrrs/csrrc with x0 / 0
            body.append(csr(op, rd, source, address))
        elif kind == 16:
            # Enter U: MPP = U, mepc = the instruction after mret.
            body.extend([*load_value(30, 0x1800), csr(3, 0, 30, 0x300), 0x00000F17,
                         imm(0x13, 30, 0, 30, 16), csr(1, 0, 30, 0x341), 0x30200073])
        elif kind == 17 and rng.randrange(3) == 0:
            # Counter write: the written value must be what the next instruction reads (write beats increment).
            body.extend([csr(2, 30, 0, 0xB02), imm(0x13, 30, 0, 30, rng.randrange(1, 64)), csr(1, 0, 30, 0xB02),
                         csr(2, rd, 0, 0xB02), csr(2, 30, 0, 0xB82), csr(1, 0, 30, 0xB82)])
        elif kind == 17 and rng.randrange(2):
            address = rng.choice(tuple(WARL))
            mask, mpps = WARL[address]
            value = rng.getrandbits(32) & mask & ~0x1800 | rng.choice(mpps)
            body.extend([*load_value(30, value), csr(1, rd, 30, address)])
        elif kind == 17:
            body.append(0x00000073)                                             # ecall (back to M from U)
        elif kind == 18:
            body.append(csr(2, rd, 0, rng.choice((0xF14, 0xC02))))
        else:
            body.append(0x0FF0000F)
    # An ecall at the end of each pass leaves the hart in M (from U it returns to M); after PASSES passes the
    # program writes 1 to tohost, which ends Spike.
    loop_back = len(body) + 2
    tail = [0x00000073, imm(0x13, 25, 0, 25, -1), branch(0, 25, 0, 8), jump(0, -loop_back * 4),
            *load_value(30, TOHOST), imm(0x13, 29, 0, 0, 1), store(2, 30, 29, 0), jump(0, 0)]
    return head + body + tail


def parse(trace):
    """Spike log -> events in order: ("retire", priv, pc, word, tokens) and ("trap", cause, epc, tval).

    Spike prints a tval line only when tval is non-zero, so a trap is closed by the next line of any other kind."""
    events, pending = [], None

    def close(tval=0):
        nonlocal pending
        if pending is not None:
            events.append(("trap", pending[0], pending[1], tval & 0xFFFFFFFF))
            pending = None
    for line in trace:
        line = line.rstrip()
        match = TVAL.match(line)
        if match:
            if pending is None:
                raise ValueError(f"tval line without an exception: {line}")
            close(int(match[1], 16))
            continue
        close()
        match = EXCEPTION.match(line)
        if match:
            pending = (TRAPS[match[1]], int(match[2], 16) & 0xFFFFFFFF)
            continue
        match = COMMIT.match(line)
        if match:
            tokens = match[4].split()
            events.append(("retire", int(match[1]), int(match[2], 16) & 0xFFFFFFFF, int(match[3], 16), tokens))
    close()
    return events


def effects(tokens):
    """rd write, memory access and CSR writes from a Spike commit line."""
    rd, data, memory, csrs, index = 0, 0, None, {}, 0
    while index < len(tokens):
        token = tokens[index]
        if re.fullmatch(r"x\d+", token):
            rd, data = int(token[1:]), int(tokens[index + 1], 16)
            index += 2
        elif token == "mem":
            address = int(tokens[index + 1], 16)
            # §2 items 1-8: this ISA workload has no H2T peripherals in Spike.
            if not (DATA <= address < DATA + 64 or TOHOST <= address < TOHOST + 16):
                raise ValueError(f"outside Spike RAM oracle: {address:#x}")
            if index + 2 < len(tokens) and tokens[index + 2].startswith("0x"):
                memory, index = ("write", address, int(tokens[index + 2], 16)), index + 3
            else:
                memory, index = ("read", address), index + 2
        elif re.fullmatch(r"c\d+_\w+", token):
            csrs[int(token[1:].split("_")[0])] = int(tokens[index + 1], 16)
            index += 2
        else:
            raise ValueError(f"unexpected Spike commit token {token!r} in {tokens}")
    return rd, data, memory, csrs


def compare(words, events):
    h2t = module_at("h2t_model", ROOT / "packages/fault-sim/h2t.py")
    from bus import Ram

    class RecordedRam(Ram):
        event = None

        def read(self, addr, size=4):
            self.event = ("read", addr)
            return super().read(addr, size)

        def write(self, addr, value, size=4):
            self.event = ("write", addr, value)
            return super().write(addr, value, size)

    bus = RecordedRam(((DATA, DATA + 64), (TOHOST, TOHOST + 16)))
    machine = h2t.H2TMachine(words, bus, BASE, halt_on_trap=False, enforce_map=False)
    counts = {"retire": 0, "trap": 0, "user_retire": 0, "csr_values": 0, "bootrom_retirements": 0}
    causes = {}
    started, bootrom = False, 0
    for number, event in enumerate(events):
        if event[0] == "retire" and not BASE <= event[2] < BASE + 4 * len(words):
            if started:
                raise ValueError(f"execution left the workload at event {number}: {event}")
            bootrom += 1
            continue
        if not started:
            # Spike's reset vector runs a few bootrom instructions first; they count in minstret.
            machine.minstret = machine.mcycle = bootrom
            counts["bootrom_retirements"] = bootrom
        started = True
        bus.event = None
        record = machine.step()
        if event[0] == "trap":
            observed = h2t.Trap(event[1], event[2], event[3], record.priv if isinstance(record, h2t.Trap) else None)
            if record != observed:
                raise ValueError(f"event {number}: Spike trap {event[1:]}, model {record}")
            counts["trap"] += 1
            causes[event[1]] = causes.get(event[1], 0) + 1
            continue
        _, priv, pc, word, tokens = event
        rd, data, memory, csrs = effects(tokens)
        expected = h2t.Retire(pc, word, rd, data, priv)
        if record != expected or bus.event != memory:
            raise ValueError(f"event {number}: Spike {expected} {memory}, model {record} {bus.event}")
        for address, value in csrs.items():
            if address in MASKED_CSRS:
                continue
            modeled = machine.csr_read(address)
            if modeled != value:
                raise ValueError(f"event {number}: CSR 0x{address:03x} Spike 0x{value:08x}, model 0x{modeled:08x}")
            counts["csr_values"] += 1
        counts["retire"] += 1
        counts["user_retire"] += priv == 0
    if counts["retire"] + counts["trap"] < 100_000 or counts["trap"] < 1000 or counts["user_retire"] < 1000:
        raise ValueError(f"too few compared events: {counts}")
    return counts, causes


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--spike", required=True)
    parser.add_argument("--gcc-prefix", required=True)
    args = parser.parse_args()
    run_id = datetime.now(timezone.utc).strftime("k2-h2t-spike-%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    folder = ROOT / "evidence" / run_id
    folder.mkdir()
    words = program(SEED)
    (folder / "workload.S").write_text(".globl _start\n.text\n_start:\n" +
                                       "".join(f"    .word 0x{word:08x}\n" for word in words), encoding="ascii")
    (folder / "spike.ld").write_text(
        "ENTRY(_start)\nPHDRS { code PT_LOAD FLAGS(7); }\n"
        "SECTIONS { .text 0x80000000 : { *(.text) } :code\n"
        "  .tohost 0x8000c000 (NOLOAD) : { tohost = .; . += 8; fromhost = .; . += 8; } }\n", encoding="ascii")
    result = {"run_id": run_id, "exit": 1, "evidence_level": "SIM", "seed": SEED,
              "spec": "v2/spec/h2t_arch.md v0.3.1 (hardware f8e4b24), historical ISA subset",
              "boundary": ("H2T functional model vs Spike rv32im_zicsr_zicntr, priv mu: retirements, privilege, rd, memory, "
                           "logged CSR values, synchronous traps; RAM only (no H2T devices); cycle/time/mip, interrupts and wfi masked; "
                           "WARL/WLRL choices (MPP 01/10, mcounteren, mcause) and fence.i not exercised")}
    try:
        launcher = []
        if sys.platform == "win32":
            cwd = execute(["wsl", "-d", "Ubuntu-D", "--", "wslpath", "-a", folder.as_posix()], folder, "wslpath").strip()
            launcher = ["wsl", "-d", "Ubuntu-D", "--cd", cwd, "--"]

        def run(argv, label, timeout=180):
            return execute([*launcher, *argv], folder, label, timeout=timeout)
        run(["sha256sum", args.spike], "spike-binary")
        run([args.gcc_prefix + "-gcc", "-march=rv32im_zicsr", "-mabi=ilp32", "-nostdlib", "-mno-relax",
             "-Wl,-T,spike.ld,--no-relax", "workload.S", "-o", "workload.elf"], "gcc")
        run([args.gcc_prefix + "-objcopy", "-O", "binary", "-j", ".text", "workload.elf", "imem.bin"], "objcopy")
        if (folder / "imem.bin").read_bytes() != b"".join(word.to_bytes(4, "little") for word in words):
            raise ValueError("linked image differs from the generated program")
        run([args.spike, "--isa=rv32im_zicsr_zicntr", "--priv=mu", "-l", "--log-commits", "--log=spike.trace",
             "-m0x80000000:0x10000", "workload.elf"], "spike")
        with (folder / "spike.trace").open(encoding="ascii") as trace:
            counts, causes = compare(words, parse(trace))
        result.update(exit=0, compared=counts, trap_causes={str(k): v for k, v in sorted(causes.items())},
                      static_words=len(words), passes=PASSES)
    except (ValueError, OSError, RuntimeError, KeyError) as error:
        result["error"] = str(error)
    trace_file = folder / "spike.trace"
    if trace_file.is_file() and trace_file.stat().st_size > 1 << 30:
        result["error"] = result.get("error", "") + f"; trace of {trace_file.stat().st_size} bytes deleted unkept"
        trace_file.unlink()
    if trace_file.is_file():
        with trace_file.open("rb") as plain, (folder / "spike.trace.gz").open("wb") as compressed:
            with gzip.GzipFile(filename="", fileobj=compressed, mode="wb", mtime=0) as stream:
                shutil.copyfileobj(plain, stream)
        trace_file.unlink()
    sources = [Path(__file__).resolve(), ROOT / "tests/isa_cases.py", ROOT / "packages/fault-sim/h2t.py",
               ROOT / "packages/fault-sim/core.py", ROOT / "packages/fault-sim/bus.py",
               ROOT / "packages/fault-sim/custom.py"]
    result["software_sha256"] = {p.relative_to(ROOT).as_posix(): sha(p.read_bytes()) for p in sources}
    result["files_sha256"] = {p.name: sha(p.read_bytes()) for p in sorted(folder.iterdir()) if p.is_file()}
    (folder / "receipt.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps({k: v for k, v in result.items() if k not in {"files_sha256", "software_sha256"}}, indent=2))
    return result["exit"]


if __name__ == "__main__":
    sys.exit(main())
