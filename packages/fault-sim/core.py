"""Functional architectural state and one-instruction stepping for Fault-V v1.

`extensions={"zmmul"}` adds MUL, MULH, MULHSU and MULHU for the 2.0 target (rv32i_zmmul).
Divide and remainder stay illegal. Without it the v1 decoder is unchanged."""
from copy import deepcopy
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from bus import BusAccessError
from custom import MASK, execute_custom, signed

CUSTOM = ("DOT4", "MUL16", "ADDSAT", "QNT8", "DOT4ACC", "MAC16", "ADD8SAT",
          "SUB8SAT", "RQNT8", "DOT2SAT", "DOT8", "DOT4SU")
LOADS = {0: (1, True), 1: (2, True), 2: (4, True), 4: (1, False), 5: (2, False)}
STORES = {0: 1, 1: 2, 2: 4}


@lru_cache(maxsize=1 << 14)
def fields(word):
    """Instruction fields and the sign-extended I immediate; cached because a program repeats few words."""
    return (word & 127, (word >> 12) & 7, word >> 25, (word >> 7) & 31, (word >> 15) & 31, (word >> 20) & 31,
            signed(word >> 20, 12))


def multiply(op, left, right):
    """Zmmul: low or high 32 bits of the 64-bit product, by signedness of each operand."""
    if op == 0:
        return left * right
    a = signed(left, 32) if op in (1, 2) else left
    b = signed(right, 32) if op == 1 else right
    return (a * b) >> 32


def alu(op, left, right, alternate=False):
    shift = right & 31
    if op == 0:
        return left - right if alternate else left + right
    if op == 1:
        return left << shift
    if op == 2:
        return int(signed(left, 32) < signed(right, 32))
    if op == 3:
        return int(left < right)
    if op == 4:
        return left ^ right
    if op == 5:
        return (signed(left, 32) if alternate else left) >> shift
    if op == 6:
        return left | right
    return left & right


@dataclass(frozen=True)
class Snapshot:
    words: tuple
    base: int
    pc: int
    registers: tuple
    halt: tuple | None
    bus: object


class Machine:
    def __init__(self, words, bus=None, base=0, extensions=frozenset()):
        if not set(extensions) <= {"zmmul"}:
            raise ValueError(f"unsupported ISA extensions: {sorted(extensions)}")
        self.extensions = frozenset(extensions)
        self.words = tuple(words)
        self.bus = bus
        self.base = base
        self.pc = base
        self.registers = [0] * 32
        self.halt = None

    def snapshot(self):
        return Snapshot(self.words, self.base, self.pc, tuple(self.registers), self.halt, deepcopy(self.bus))

    def restore(self, state):
        if (self.words != state.words or self.base != state.base
                or len(state.registers) != 32 or state.registers[0] != 0):
            raise ValueError("snapshot belongs to a different image or has invalid x0")
        self.pc, self.halt = state.pc, state.halt
        self.registers = list(state.registers)
        self.bus = deepcopy(state.bus)

    def stop(self, cause, addr=0):
        self.halt = (cause, self.pc, addr)

    def step(self):
        if self.halt is not None:
            return None
        pc = self.pc
        offset = pc - self.base
        if pc & 3:
            self.stop(2, pc)
            return None
        if offset < 0 or offset >= len(self.words) * 4:
            self.stop(3, pc)
            return None
        word = self.words[offset // 4]
        next_pc = (pc + 4) & MASK
        opcode, f3, f7, rd, rs1, rs2, immediate = fields(word)
        left, right = self.registers[rs1], self.registers[rs2]

        if word in (0x73, 0x100073):
            self.stop(8 if word == 0x73 else 9)
            return None
        if opcode == 0x63 and f3 in (0, 1, 4, 5, 6, 7):
            # beq/bne, blt/bge, bltu/bgeu: the odd funct3 of each pair is the opposite of the even one.
            holds = left == right if f3 < 2 else alu(2 if f3 < 6 else 3, left, right)
            if holds != f3 & 1:
                delta = ((word >> 31) << 12) | ((word >> 7 & 1) << 11)
                delta |= ((word >> 25 & 63) << 5) | ((word >> 8 & 15) << 1)
                next_pc = (pc + signed(delta, 13)) & MASK
            rd, value = 0, 0
        elif (opcode == 0x03 and f3 in LOADS) or (opcode == 0x23 and f3 in STORES):
            reading = opcode == 0x03
            size, extends = LOADS[f3] if reading else (STORES[f3], False)
            addr = (left + (immediate if reading else signed((f7 << 5) | rd, 12))) & MASK
            access_cause = 6 if reading else 7
            if addr % size:
                self.stop(4 if reading else 5, addr)
                return None
            if self.bus is None or (addr >> 12 == 0x20000 and size != 4):
                self.stop(access_cause, addr)
                return None
            try:
                if reading:
                    raw = self.bus.read(addr, size)
                    value = signed(raw, size * 8) if extends else raw
                else:
                    self.bus.write(addr, right & ((1 << (size * 8)) - 1), size)
                    rd, value = 0, 0
            except BusAccessError:
                self.stop(access_cause, addr)
                return None
        elif opcode == 0x6f:
            delta = ((word >> 31) << 20) | ((word >> 12 & 255) << 12)
            delta |= ((word >> 20 & 1) << 11) | ((word >> 21 & 1023) << 1)
            value, next_pc = next_pc, (pc + signed(delta, 21)) & MASK
        elif opcode == 0x67 and f3 == 0:
            value, next_pc = next_pc, ((left + immediate) & MASK) & ~1
        elif opcode in (0x17, 0x37):
            value = (pc if opcode == 0x17 else 0) + (word & 0xfffff000)
        elif opcode == 0x13 and (f3 not in (1, 5) or f7 == 0 or (f3 == 5 and f7 == 32)):
            value = alu(f3, left, rs2 if f3 in (1, 5) else immediate & MASK, f3 == 5 and f7 == 32)
        elif opcode == 0x33 and (f7 == 0 or (f7 == 32 and f3 in (0, 5))):
            value = alu(f3, left, right, f7 == 32)
        elif opcode == 0x33 and f7 == 1 and f3 < 4 and "zmmul" in self.extensions:
            value = multiply(f3, left, right)
        elif opcode == 0x0b and (f7 == 1 or (f7 == 0 and f3 < 4)):
            value = execute_custom(CUSTOM[f3 + (4 if f7 else 0)], left, right, self.registers[rd])
        elif opcode == 0x0f and f3 == 0:
            rd, value = 0, 0
        else:
            self.stop(1)
            return None

        if next_pc & 3:
            self.stop(2, next_pc)
            return None
        value &= MASK
        if rd:
            self.registers[rd] = value
        self.pc = next_pc
        return pc, word, rd, value if rd else 0, int(bool(rd))


def run(words, bus=None, *, base=0, max_steps=4096, extensions=frozenset()):
    machine = Machine(words, bus, base, extensions)
    commits = []
    for _ in range(max_steps):
        commit = machine.step()
        if machine.halt is not None:
            return commits, machine.halt
        commits.append(commit)
    raise ValueError("CPU exceeded instruction budget")
