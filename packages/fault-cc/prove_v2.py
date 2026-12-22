"""Prove that a compiled 2.0 image computes its model for every input stream (`fv v2 prove`).

The image is run once in FaultSim, with the CPU and sequencer models unchanged. Next to every register and memory byte that
depends on the input stands its exact term (proof_terms.py): which samples, which weights, which rounding. The reference of
the numeric contract (fault-nn/stream_v2.py), also unchanged, runs on symbols instead of numbers and gives the terms that
the outputs must have. Equal terms are equal for every stream, not only for the one that ran.

This is sound because nothing else may depend on the input. An address, a command or a device register that does is refused.
A branch that does is followed on both sides: a decision on one sum (software rounding) is joined again behind it, and the
comparisons that choose the class are followed for every possible order of the logits. What has no exact rule ends the
proof with NOT_PROVEN. An image that is wrong ends with DIFFERS and a stream that shows it.

What has to be trusted: this module and proof_terms.py, the CPU and sequencer models (checked against Spike and against
recorded RTL runs), and stream_v2.py as the meaning of the model.
"""
from collections import namedtuple
from importlib.util import module_from_spec, spec_from_file_location
from itertools import chain
from math import gcd
from pathlib import Path
import random

import numpy as np

from bus import Ram
from core import CUSTOM, LOADS, STORES, Machine, alu, fields
from custom import MASK, signed
import lower_v2
from proof_terms import ARRAYS, PRODUCTS, Function, Lanes, Linear, Terms, Unsupported, bounded, contract
from seq_v2 import CAUSES, SPACE, ModelBus, Sequencer
import stream_v2

LIMIT = 10_000_000                                         # instructions for each hop
BLOCK = 64                                                 # hops whose reference terms are made together
NAMES = ("add", "sll", "slt", "sltu", "xor", "srl", "or", "and")
FIRST, SECOND = {0x03, 0x0B, 0x13, 0x23, 0x33, 0x63, 0x67}, {0x0B, 0x23, 0x33, 0x63}       # opcodes that read rs1, rs2
LOAD, STORE, BRANCH, JUMP, CALL = 0x03, 0x23, 0x63, 0x67, 0x6F
POISON = object()                                          # differs between the ways to this place; must not be used
Choice = namedtuple("Choice", "f3 x y target after")
State = namedtuple("State", "pc registers shadow words traces stores facts live")


class Differs(Exception):
    """An output of the image is not the reference's. `stream` shows it, if one was found."""
    stream = None


# ----- the reference on symbols
class Symbol:
    __slots__ = ("number", "value")

    def __init__(self, number, value):
        self.number, self.value = number, value

    def __rmul__(self, factor):
        return Sum(0, factor, self)

    def __radd__(self, before):
        return Sum(before, 1, self)


class Sum:
    """before + factor * item. A chain, so that adding a product does not copy the sum."""
    __slots__ = ("before", "factor", "item")

    def __init__(self, before, factor, item):
        self.before, self.factor, self.item = before, factor, item

    def __add__(self, other):
        if type(other) is Sum and type(other.before) is int and other.before == 0:
            return Sum(self, other.factor, other.item)
        return Sum(self, 1, other)

    def __radd__(self, before):
        if type(self.before) is int and self.before == 0:
            return Sum(before, self.factor, self.item)
        return Sum(before, 1, self)

    def __rmul__(self, factor):
        return Sum(0, factor, self)

    def parts(self):
        """The constant and [(factor, Symbol)]."""
        constant, found, work = 0, [], [(1, self)]
        while work:
            scale, node = work.pop()
            while type(node) is Sum:
                if type(node.item) is Symbol:
                    found.append((scale * node.factor, node.item))
                else:
                    work.append((scale * node.factor, node.item))
                node = node.before
            constant += scale * node
        return constant, found

    def linear(self):
        constant, found = self.parts()
        terms = {}
        for factor, symbol in found:
            terms[symbol.number] = terms.get(symbol.number, 0) + factor
        return Linear({number: factor for number, factor in terms.items() if factor}, constant)

    @property
    def value(self):
        constant, found = self.parts()
        return constant + sum(factor * symbol.value for factor, symbol in found)

    # stream_v2 picks the class of the stream that runs; the proof compares it and checks every other order itself
    def __eq__(self, other):
        return self.value == getattr(other, "value", other)

    def __gt__(self, other):
        return self.value > getattr(other, "value", other)

    def __lt__(self, other):
        return self.value < getattr(other, "value", other)


class Reference:
    """stream_v2.stream on symbols: the terms of (logits, class) for each hop."""

    def __init__(self, terms, ir, hop, epoch_at, stream):
        spec = spec_from_file_location("stream_v2_on_symbols", Path(__file__).resolve().parents[1] / "fault-nn/stream_v2.py")
        self.module = module_from_spec(spec)               # a copy of its own: its rounding function is replaced here
        spec.loader.exec_module(self.module)
        self.exact, self.module.relu_rq = self.module.relu_rq, self.rounded
        self.terms, self.ir, self.hop, self.epoch_at, self.stream = terms, ir, hop, epoch_at, stream
        self.samples = []
        self.settle = settle(ir, hop)

    def rounded(self, total, multiplier, shift):
        if type(total) is int:
            return self.exact(total, multiplier, shift)
        symbolic, number = self.terms.requantized(total.linear().key(), multiplier & 0xFFFF | shift << 16, 1)
        return Symbol(number, self.terms.value[number]) if symbolic else number

    def upto(self, count):
        """The first `count` samples of the stream as symbols."""
        for i in range(len(self.samples), count):
            self.samples.append(Symbol(self.terms.symbol(("sample", i), -128, 127, self.stream[i]), self.stream[i]))
        return self.samples

    def block(self, first, last):
        """Hops first..last-1. Older samples than the receptive field cannot reach them, so the stream starts just before."""
        start, terms = max(0, first - self.settle), self.terms
        self.upto(last * self.hop)
        epoch = None if self.epoch_at is None or self.epoch_at <= start else self.epoch_at - start
        found = self.module.stream(self.ir, self.samples[start * self.hop:last * self.hop], self.hop, epoch_at=epoch)
        return [([x.linear() if type(x) is Sum else x for x in logits], best) for logits, best, _ in found[first - start:]]


def settle(ir, hop):
    """Hops after which no output depends on anything before the stream."""
    field, step = 1, 1
    for layer in ir["convs"]:
        field += (layer["taps"] - 1) * step
        step *= layer["stride"]
    return -(-((ir["frames"] - 1) * step + field) // hop)


# ----- the image with terms
class ShadowRam(Ram):
    """SRAM that knows which bytes depend on the input."""

    def __init__(self, regions, dmem, scratchpad):
        super().__init__(regions)
        self.dmem, self.scratchpad = dmem, scratchpad
        self.symbols = np.zeros(4 * SPACE, dtype=np.int64)  # by the engine's byte address; 0: the same for every input
        self.sums, self.constants = {}, set()               # word address -> term of a 32-bit word; words used as weights

    def place(self, addr):
        return addr - self.dmem if addr < self.scratchpad else addr - self.scratchpad + SPACE * 2

    def write(self, addr, value, size=4):
        super().write(addr, value, size)
        word = addr & ~3
        if word in self.constants:
            raise Differs(f"the program overwrites a weight or bias at 0x{addr:08x}")
        if self.sums.pop(word, None) is not None and size != 4:
            raise Unsupported("a store to a part of a 32-bit sum")
        at = self.place(addr)
        self.symbols[at:at + size] = 0

    def before(self, addr):
        """What `restore` needs to undo a store to this word."""
        word, at = addr & ~3, self.place(addr & ~3)
        return word, self.words.get(word), self.partial_masks.get(word), self.symbols[at:at + 4].copy(), self.sums.get(word)

    def restore(self, word, value, mask, symbols, term):
        at = self.place(word)
        self.symbols[at:at + 4] = symbols
        for table, item in ((self.words, value), (self.partial_masks, mask), (self.sums, term)):
            table.pop(word, None)
            if item is not None:
                table[word] = item

    def keep(self, addr, size, term, byte):
        """The term of the value that was just stored; byte: the symbol, if the term is one symbol that fits a byte."""
        at = self.place(addr)
        if size == 4 and type(term) is not Lanes:
            self.sums[addr] = term
        elif size == 1 and byte is not None:
            self.symbols[at] = byte
        elif type(term) is Lanes:
            self.symbols[at:at + size] = term.symbols[:size]
        else:
            raise Unsupported(f"a {size}-byte store of a sum")


class TracedSequencer(Sequencer):
    def __init__(self, memory, dmem, scratchpad, terms):
        super().__init__(memory, dmem, scratchpad)
        self.terms, self.matrices = terms, {}

    def engine(self, entry, source, ring, output, requantize):
        failed = super().engine(entry, source, ring, output, requantize)
        if not failed:
            self.trace(entry, source, ring, output, requantize)
        return failed

    def matrix(self, entry, outputs, groups):
        weights, step, biases = entry[3:6]
        key = weights, step, biases, outputs, groups
        if key not in self.matrices:
            rows = [np.frombuffer(self.load(weights + i * step, groups), dtype=np.int8) for i in range(outputs)]
            rows, bias = np.array(rows, dtype=np.int64), np.frombuffer(self.load(biases, outputs), dtype="<i4").astype(np.int64)
            words = {weights + i * step + g for i in range(outputs) for g in range(groups)} | {biases + i for i in range(outputs)}
            memory, addresses = self.memory, {self.byte_address(word) for word in words}
            if memory.symbols[[4 * word + i for word in words for i in range(4)]].any() or addresses & memory.sums.keys():
                raise Unsupported("a weight or bias depends on the input")
            if (np.abs(bias) + 128 * np.abs(rows).sum(axis=1) >= 1 << 31).any():
                raise Unsupported("an accumulator can leave 32 bits")
            memory.constants |= addresses
            self.matrices[key] = rows, bias
        return self.matrices[key]

    def trace(self, entry, source, ring, output, requantize):
        """The terms of the outputs of a job that just ran."""
        outputs, groups, memory, terms = entry[2] & 0x7FF, entry[2] >> 16, self.memory, self.terms
        words = np.arange(source, source + groups)
        if ring:
            words[words >= ring[0]] -= ring[1]
        if memory.sums and any(self.byte_address(word) in memory.sums for word in words.tolist()):
            raise Unsupported("the engine reads the bytes of a 32-bit sum")
        rows, constant = self.matrix(entry, outputs, groups)
        numbers = memory.symbols[(4 * words[:, None] + np.arange(4)).ravel()]
        known = numbers == 0
        if known.any():
            data = b"".join(self.load(word, 1) for word in words.tolist())
            constant = constant + rows[:, known] @ np.frombuffer(data, dtype=np.int8)[known].astype(np.int64)
            numbers, rows = numbers[~known], rows[:, ~known]
        order = np.argsort(numbers, kind="stable")
        numbers, rows = numbers[order], rows[:, order]
        if (numbers[1:] == numbers[:-1]).any():             # equal channels are one symbol
            numbers, first = np.unique(numbers, return_index=True)
            rows = np.add.reduceat(rows, first, axis=1)
        used = rows != 0
        shared, whole = numbers.tobytes(), used.all(axis=1).tolist()
        stored = self.load(output, outputs + 3 >> 2 if requantize else outputs)
        for i in range(outputs):
            key = ((shared, rows[i].tobytes()) if whole[i] else (numbers[used[i]].tobytes(), rows[i][used[i]].tobytes()))
            key += (int(constant[i]),)
            if requantize:
                symbolic, number = terms.requantized(key, entry[6], entry[0] >> 8 & 1)
                self.same(terms.value[number] if symbolic else number, signed(stored[i], 8))
                memory.symbols[4 * output + i] = number if symbolic else 0
            else:
                term = Linear(dict(zip(*(memoryview(part).cast("q").tolist() for part in key[:2]))), key[2])
                self.same(terms.evaluate(term), int.from_bytes(stored[4 * i:4 * i + 4], "little", signed=True))
                if term.terms:
                    memory.sums[self.byte_address(output + i)] = term

    @staticmethod
    def same(term_value, value):
        if term_value != value:
            raise AssertionError(f"the prover's term gives {term_value}, the run {value}")


class TracedBus(ModelBus):
    def __init__(self, manifest, inputs, terms):
        super().__init__(manifest, inputs)
        dmem, scratchpad = self.map["dmem"][0], self.map["scratchpad"][0]
        self.memory = ShadowRam(self.memory.regions, dmem, scratchpad)
        self.sequencer = TracedSequencer(self.memory, dmem, scratchpad, terms)


class Tracer:
    def __init__(self, ir, image, loads, manifest, hops, limit=LIMIT):
        _, self.epoch_at, ranges = lower_v2.variant(ir, image["variant"], image["hop"], hops, epoch_at=image["epoch_at"])
        stream = random.Random(0).choices(range(-128, 128), k=hops * image["hop"])
        first = ir["fc1"]
        reach = max(abs(b) + 127 * (ir["frames"] if ir["head"] == "gap" else 1) * sum(map(abs, row))
                    for row, b in zip(first["weights"], first["bias"], strict=True))
        self.terms = Terms([(first["multiplier"], first["shift"])], reach)
        self.reference = Reference(self.terms, ir, image["hop"], self.epoch_at, stream)
        self.fed = [i for start, end in ranges for i in range(start, end)]
        self.bus = TracedBus(manifest, packed([stream[i] for i in self.fed]), self.terms)
        self.machine = booted(self.bus, loads)
        self.shadow, self.output = [None] * 32, []
        self.port = self.bus.map["stream_io"][0]
        self.hops, self.size = hops, len(ir["classes"]) + 2
        self.expected, self.records, self.marks = [], 0, [1, 1]
        self.facts, self.inside, self.meetings = None, 0, {}
        self.stores, self.undo = [], []                     # inside an output record: every store and how to undo it
        self.steps = self.orders = self.joined = 0
        self.limit = self.deadline = limit
        self.doubt, self.searches = None, 12                # the first difference without a stream that shows it

    # ----- one instruction
    def step(self):
        """Run one instruction and find the term of its result. A branch that depends on the input is returned instead."""
        machine, shadow = self.machine, self.shadow
        pc = machine.pc
        if pc & 3 or pc >> 2 >= len(machine.words):
            return machine.step()
        self.steps += 1
        if self.steps > self.deadline:
            raise Unsupported(f"no output record within {self.limit} instructions")
        opcode, f3, f7, rd, rs1, rs2, immediate = fields(machine.words[pc >> 2])
        x = shadow[rs1] if opcode in FIRST else None
        y = shadow[rs2] if opcode in SECOND else None
        if x is POISON or y is POISON:
            raise Unsupported("a value is used that differs between two ways through the program")
        if opcode == LOAD:
            if x is not None:
                raise Unsupported("a load address depends on the input")
            addr, consumed = machine.registers[rs1] + immediate & MASK, self.bus.consumed
            machine.step()
            if machine.halt is None and rd:
                shadow[rd] = self.loaded(addr, f3, consumed, machine.registers[rd])
        elif opcode == STORE:
            if x is not None:
                raise Unsupported("a store address depends on the input")
            self.store(machine.registers[rs1] + signed(f7 << 5 | rd, 12) & MASK, STORES.get(f3, 4), y)
        elif x is None and y is None and not (opcode == 0x0B and shadow[rd] is not None):
            machine.step()
            if rd and opcode != BRANCH:
                shadow[rd] = None
        elif opcode == BRANCH:
            return self.branch(pc, machine.words[pc >> 2], f3, *self.operands(x, y, rs1, rs2))
        else:
            x, y = self.operands(x, y, rs1, rs2)
            machine.step()
            if machine.halt is not None:
                return None
            if opcode == 0x13:
                name, y = "sra" if f3 == 5 and f7 == 32 else NAMES[f3], rs2 if f3 in (1, 5) else immediate & MASK
            elif opcode == 0x33:
                name = PRODUCTS[f3] if f7 == 1 else {0: "sub", 5: "sra"}[f3] if f7 == 32 else NAMES[f3]
            elif opcode == 0x0B and CUSTOM[f3 + (4 if f7 else 0)] == "RQNT8":
                name = "rqnt8"
            else:
                raise Unsupported("a jump or an instruction without an exact rule uses the input")
            if rd:
                shadow[rd] = self.checked(self.terms.operate(name, x, y), machine.registers[rd])
        return None

    def operands(self, x, y, rs1, rs2):
        registers = self.machine.registers
        return registers[rs1] if x is None else x, registers[rs2] if y is None else y

    def checked(self, term, value):
        """The term as a shadow, after comparing it with the value of the stream that runs."""
        if type(term) is Linear:
            TracedSequencer.same(self.terms.evaluate(term) & MASK, value)
        elif type(term) is int:
            TracedSequencer.same(term, value)
            return None
        return term

    def loaded(self, addr, f3, consumed, value):
        memory, size = self.bus.memory, LOADS[f3][0]
        if not memory.covers(addr, size):
            if self.inside or self.facts is not None:
                raise Unsupported("a device register is read after a decision on the input")
            if addr == self.port + 4:
                raise Unsupported("the level of the input FIFO depends on when the host sends")
            if addr == self.port:
                fed = self.fed[4 * consumed:4 * consumed + 4]
                samples = self.reference.upto(fed[-1] + 1)
                return Lanes([samples[i].number for i in fed] + [0] * (4 - len(fed)))
            return None
        if addr & ~3 in memory.sums:
            if size != 4:
                raise Unsupported("a load of a part of a 32-bit sum")
            return memory.sums[addr]
        at = memory.place(addr)
        symbols = memory.symbols[at:at + size].tolist()
        if not any(symbols):
            return None
        if size == 1 and (f3 == 0 or self.terms.low[symbols[0]] >= 0):
            return Linear({symbols[0]: 1})
        if f3 == 1:
            raise Unsupported("a signed halfword of the input")
        known = sum(value & 255 << 8 * i for i, symbol in enumerate(symbols) if not symbol)
        return Lanes(symbols + [0] * (4 - size), known)

    def store(self, addr, size, term):
        if self.inside:
            raise Unsupported("a store on one side of a decision")
        bus, written = self.bus, len(self.bus.output)
        in_memory, value = bus.memory.covers(addr, size), self.machine.registers[self.machine.words[self.machine.pc >> 2] >> 20 & 31]
        if self.facts is not None and in_memory:
            self.stores.append((addr, size, value, term))
            self.undo.append(bus.memory.before(addr))
        self.machine.step()
        if self.machine.halt is not None:
            return
        if len(bus.output) > written:
            self.output.append(term)
        elif self.facts is not None and not in_memory:
            raise Unsupported("a command inside the output record")
        elif term is not None:
            if not in_memory:
                raise Unsupported("a command or device register depends on the input")
            bus.memory.keep(addr, size, self.terms.lanes(term), self.terms.byte(term))

    # ----- branches that depend on the input
    def branch(self, pc, word, f3, x, y):
        delta = word >> 31 << 12 | (word >> 7 & 1) << 11 | (word >> 25 & 63) << 5 | (word >> 8 & 15) << 1
        choice = Choice(f3, x, y, pc + signed(delta, 13) & MASK, pc + 4)
        holds = None if Function in (type(x), type(y)) else self.decided(f3 >> 1, self.terms.linear(x), self.terms.linear(y))
        if holds is None:
            return choice
        self.machine.pc = choice.target if holds != f3 & 1 else choice.after
        return None

    def comparable(self, kind, a, b):
        """Do the words compare like the numbers? Signed ones must fit 32 bits, unsigned ones must not be negative."""
        limits = self.terms.limits(a), self.terms.limits(b)
        return all(bounded(*pair) for pair in limits) and (kind != 3 or min(limits)[0] >= 0)

    def decided(self, kind, a, b):
        """Does a == b (kind 0), a < b signed (2) or unsigned (3) hold for every input, for none, or is it open (None)?"""
        if not self.comparable(kind, a, b):
            return None
        low, high = self.terms.limits(a.plus(b, -1))
        if kind == 0:
            return False if low > 0 or high < 0 else True if low == high == 0 else None
        holds = True if high < 0 else False if low >= 0 else None
        if self.facts is not None:
            left, right = a.key(), b.key()
            if holds is None and self.facts.get((right, left)):
                holds = True
            elif holds is None and (left, right) in self.facts:
                holds = False
            if holds is not None:
                self.facts = learned(self.facts, *((right, left, True) if holds else (left, right, False)))
        return holds

    def concretely(self, choice):
        """Does the branch condition (without its negation) hold in the stream that runs?"""
        registers, word = self.machine.registers, self.machine.words[self.machine.pc >> 2]
        left, right = registers[word >> 15 & 31], registers[word >> 20 & 31]
        return left == right if choice.f3 < 2 else bool(alu(2 if choice.f3 < 6 else 3, left, right))

    def join(self, choice):
        """Follow both sides of a decision on one sum to where they meet. A register that differs is "if" of both sides."""
        machine, terms = self.machine, self.terms
        meeting, live = self.meeting(machine.pc), self.concretely(choice)
        variable, condition = terms.placed(("eq", "", "slt", "sltu")[choice.f3 >> 1], choice.x, choice.y)
        before, ends = (list(machine.registers), list(self.shadow)), {}
        self.inside += 1
        for holds in (True, False):
            machine.registers[:], self.shadow[:] = before
            machine.pc = choice.target if holds != choice.f3 & 1 else choice.after
            for _ in range(10_000):
                if machine.pc == meeting:
                    break
                nested = self.step()
                if machine.halt is not None:
                    raise Unsupported("a decision on the input can stop the program")
                if nested is not None:
                    self.join(nested)
            else:
                raise Unsupported("the two sides of a decision do not meet")
            ends[holds] = list(machine.registers), list(self.shadow)
        self.inside -= 1
        self.joined += 1
        machine.registers[:] = ends[live][0]
        for i in range(1, 32):
            a, b = (value[i] if term[i] is None else term[i] for value, term in (ends[True], ends[False]))
            if not same(a, b):
                self.shadow[i] = POISON
                if a is not POISON and b is not POISON:
                    try:
                        self.shadow[i] = self.checked(terms.either(variable, condition, a, b), machine.registers[i])
                    except Unsupported:
                        pass

    def meeting(self, branch):
        """The first instruction that every way from this branch reaches (its immediate postdominator); a call counts as
        its next instruction. Only a guess where to join: both sides are then really followed to that place."""
        if branch in self.meetings:
            return self.meetings[branch]
        words, following, work = self.machine.words, {}, [branch]
        while work:
            pc = work.pop()
            if pc in following or pc >> 2 >= len(words):
                continue
            word = words[pc >> 2]
            opcode, rd = word & 127, word >> 7 & 31
            if opcode == BRANCH:
                delta = word >> 31 << 12 | (word >> 7 & 1) << 11 | (word >> 25 & 63) << 5 | (word >> 8 & 15) << 1
                ways = [pc + 4, pc + signed(delta, 13)]
            elif opcode == CALL and not rd:
                delta = word >> 31 << 20 | (word >> 12 & 255) << 12 | (word >> 20 & 1) << 11 | (word >> 21 & 1023) << 1
                ways = [pc + signed(delta, 21)]
            else:
                ways = [] if opcode == JUMP or word in (0x73, 0x100073) else [pc + 4]
            following[pc] = ways
            work += ways
        order = sorted(following)
        bit = {pc: 1 << i for i, pc in enumerate(order)}
        everything = (1 << len(order)) - 1
        reached = dict.fromkeys(order, everything)
        changed = True
        while changed:
            changed = False
            for pc in reversed(order):
                common = everything if following[pc] else 0
                for way in following[pc]:
                    common &= bit[branch] if way == branch else reached.get(way, 0)
                new = common | bit[pc]
                changed |= new != reached[pc]
                reached[pc] = new
        common = reached[following[branch][0]] & reached[following[branch][1]] & ~bit[branch]
        later = [pc for pc in order if common & bit[pc]]
        if not later:
            raise Unsupported("a decision on the input has no place where its sides meet")
        # the nearest one is itself followed by all the others
        self.meetings[branch] = max(later, key=lambda pc: (reached[pc] & common).bit_count())
        return self.meetings[branch]

    # ----- the output record of a hop
    def record(self):
        """The header is written. Follow every possible order of the logits to the end of the record and check each."""
        base, end = self.records * self.size, (self.records + 1) * self.size
        self.facts = {}
        ready, done = {None: self.suspended(base, True)}, []
        while ready:
            level, ready = ready, {}
            for state in level.values():
                self.resume(base, state)
                choice = None
                while choice is None and len(self.bus.output) < end:
                    choice = self.step()
                    if self.machine.halt is not None:
                        raise Differs(f"the program stops inside the record, halt {self.machine.halt}")
                if choice is None:
                    done.append(self.suspended(base, state.live))
                    continue
                numbers = choice.f3 >= 4 and Function not in (type(choice.x), type(choice.y))
                a, b = (self.terms.linear(x) if numbers else None for x in (choice.x, choice.y))
                if not numbers or not self.comparable(choice.f3 >> 1, a, b):
                    raise Unsupported("a decision inside the output record that does not compare two logits")
                a, b = a.key(), b.key()
                live, facts = self.concretely(choice), self.facts
                for less in (True, False):
                    self.facts = learned(facts, *((b, a, True) if less else (a, b, False)))
                    self.machine.pc = choice.target if less != choice.f3 & 1 else choice.after
                    new = self.suspended(base, state.live and live == less)
                    key = new.pc, new.registers, new.words, *(name(term) for term in new.shadow + new.traces), *written(new)
                    old = ready.get(key)
                    if old is not None:                     # the same state by another way: only common facts remain
                        both = {pair: strict and new.facts[pair] for pair, strict in old.facts.items() if pair in new.facts}
                        new = new._replace(facts=both, live=old.live or new.live)
                    ready[key] = new
        self.check(done)
        self.resume(base, next(state for state in done if state.live))
        if any(state.pc != self.machine.pc or written(state) != written(done[0]) for state in done):
            raise Unsupported("the order of the logits changes the memory or the way after the class")
        for i in range(32):
            if any(state.registers[i] != self.machine.registers[i] or not same(state.shadow[i], self.shadow[i]) for state in done):
                self.shadow[i] = POISON
        self.facts, self.stores, self.undo = None, [], []
        self.orders += len(done)
        self.records += 1
        self.deadline = self.steps + self.limit

    def suspended(self, base, live):
        return State(self.machine.pc, tuple(self.machine.registers), tuple(self.shadow), tuple(self.bus.output[base:]),
                     tuple(self.output[base:]), tuple(self.stores), self.facts, live)

    def resume(self, base, state):
        self.machine.pc, self.machine.registers[:], self.shadow[:] = state.pc, state.registers, state.shadow
        self.bus.output[base:], self.output[base:], self.facts = state.words, state.traces, state.facts
        memory = self.bus.memory
        while self.undo:                                    # the stores of the path before this one
            memory.restore(*self.undo.pop())
        self.stores = list(state.stores)
        for addr, size, value, term in state.stores:
            self.undo.append(memory.before(addr))
            memory.write(addr, value & (1 << 8 * size) - 1, size)
            if term is not None:
                memory.keep(addr, size, self.terms.lanes(term), self.terms.byte(term))

    def split(self, state, numbers):
        """A class word that is computed with one comparison of two logits instead of a branch: one state for each result."""
        last = state.traces[-1]
        number = next(iter(last.terms)) if type(last) is Linear and len(last.terms) == 1 else None
        if number not in self.terms.floors or (self.terms.low[number], self.terms.high[number]) != (-1, 0):
            return [state]
        keys = [term.key() for term in numbers]
        pair = next(((a, b) for a, x in zip(keys, numbers) for b, y in zip(keys, numbers)
                     if x.plus(y, -1).key() == self.terms.floors[number].key()), None)
        if pair is None:
            return [state]
        return [state._replace(words=(*state.words[:-1], last.constant + result * last.terms[number] & MASK),
                               traces=(*state.traces[:-1], None), live=state.live and self.terms.value[number] == result,
                               facts=learned(state.facts, *((*pair, False) if result == 0 else (*reversed(pair), True))))
                for result in (0, -1)]                      # the floor of (a - b) / 2^32 is -1 when a < b

    def check(self, done):
        """Every order of the logits must give the header, the logits and the class of the reference."""
        logits, best = self.expected[self.records]
        numbers = [self.terms.linear(x) for x in logits]
        for state in chain.from_iterable(self.split(state, numbers) for state in done):
            (header, *words, chosen), (first, *traces, last) = state.words, state.traces
            if header >> 24 == 0xEE:
                raise Differs(f"sequencer error {CAUSES[self.bus.sequencer.cause]}")
            if first is not None or header != 0xF2000000 | self.records & 0xFFFFFF:
                raise Differs(f"header {header:08x}")
            got = [word if trace is None else trace if type(trace) is Function else self.terms.linear(trace)
                   for word, trace in zip(words, traces)]
            for k, (one, other) in enumerate(zip(got, numbers)):
                if not same(one, self.terms.word(other)):
                    return self.differing(k, one, other)    # the class of other logits says nothing
            if last is not None or chosen >= len(logits) or state.live and chosen != best:
                raise Differs("the class word is wrong")
            for k, other in enumerate(numbers):
                low = self.terms.limits(numbers[chosen].plus(other, -1))[0]
                known = state.facts.get((numbers[chosen].key(), other.key()))
                if k != chosen and not (low > 0 or known or k > chosen and (low == 0 or known is not None)):
                    raise Differs(f"class {chosen} is chosen although class {k} can be the right one")

    def differing(self, k, got, wanted):
        """Two terms differ. Their values may still agree here, for example while most frames are start-up zeros. The logits
        change nothing that follows, so the run goes on until a hop shows the difference."""
        self.doubt = self.doubt or f"hop {self.records}: logit {k} is another function of the input than the reference"
        if type(got) is Function or not self.searches:
            raise Differs(self.doubt)
        self.searches -= 1
        stream = self.terms.telling(self.terms.linear(got), wanted, self.hops * self.reference.hop)
        if stream:
            error = Differs(self.doubt)
            error.stream = stream
            raise error

    # ----- the whole stream
    def run(self):
        hops, block = self.hops, max(BLOCK, self.reference.settle)
        while self.machine.halt is None:
            if self.records == len(self.expected) and self.records < hops:
                self.terms.forget(self.marks.pop(0))
                self.marks.append(len(self.terms.low))
                self.expected += self.reference.block(self.records, min(hops, self.records + block))
            choice = self.step()
            if choice is not None:
                self.join(choice)
            elif len(self.output) > self.records * self.size:
                if self.records == hops:
                    raise Differs("the program writes more records than the stream has hops")
                self.record()
        halt = self.machine.halt
        if self.records != hops or halt[0] != 6 or halt[2] != self.port:
            raise Differs(f"the program does not wait for input after the last hop, halt {halt}")
        if self.doubt:
            raise Differs(self.doubt)
        # The whole stream that ran, with plain numbers and in one piece.
        plain = expected_words(self.reference.ir, self.reference.stream, self.reference.hop, self.epoch_at)
        TracedSequencer.same(plain, self.bus.output)


def name(term):
    """Something hashable that is equal for equal terms."""
    return (term.key() if type(term) is Linear else (term.variable, term.node) if type(term) is Function
            else (term.symbols, term.known) if type(term) is Lanes else term)


def written(state):
    return tuple((addr, size, value, name(term)) for addr, size, value, term in state.stores)


def same(a, b):
    return a is b or type(a) is type(b) and name(a) == name(b)


def learned(facts, greater, smaller, strict):
    """The order facts {(a, b): is a > b, not only a >= b} with one more, closed under transitivity."""
    above = [(greater, False)] + [(a, s) for (a, b), s in facts.items() if b == greater]
    below = [(smaller, False)] + [(b, s) for (a, b), s in facts.items() if a == smaller]
    facts = dict(facts)
    for a, first in above:
        for b, last in below:
            facts[a, b] = facts.get((a, b), False) or strict or first or last
    return facts


def packed(samples):
    """The words of the input FIFO."""
    return [sum((value & 255) << 8 * at for at, value in enumerate(samples[k:k + 4])) for k in range(0, len(samples), 4)]


def booted(bus, loads):
    code = bus.map["dmem"][0]
    for addr, word in loads:
        if addr >= code:
            bus.memory.write(addr, word)
    return Machine([word for addr, word in loads if addr < code], bus, extensions={"zmmul"})


def simulated(loads, manifest, words, limit):
    """The bus after the image ran on one stream in FaultSim."""
    machine = booted(ModelBus(manifest, words), loads)
    for _ in range(limit):
        if machine.step() is None:
            break
    return machine.bus


def expected_words(ir, stream, hop, epoch_at):
    words = []
    for h, (logits, best, _) in enumerate(stream_v2.stream(ir, stream, hop, epoch_at=epoch_at)):
        words += [0xF2000000 | h & 0xFFFFFF, *(value & MASK for value in logits), best]
    return words


def default_hops(ir, image, loads, manifest, limit):
    """Enough hops that every ring was filled from each of its places after the first outputs without start-up zeros."""
    hop, before = image["hop"], image["epoch_at"] or 0
    _, _, ranges = lower_v2.variant(ir, image["variant"], hop, before + 1, epoch_at=image["epoch_at"])
    rings = simulated(loads, manifest, [0] * ((ranges[0][1] - ranges[0][0]) // 4), limit).sequencer.rings
    step, periods = 1, [1]
    for ring, layer in enumerate([None, *ir["convs"]]):
        step *= layer["stride"] if layer else 1
        frames = rings[ring][1]
        periods.append(frames // gcd(frames, hop // step) if frames else 1)
    return before + settle(ir, hop) + max(periods) + 1


def rounding_agrees(ir):
    """RQNT8 of the hardware model and the rounding rule of the contract are the same function for every accumulator."""
    limit = 127 * (ir["frames"] if ir["head"] == "gap" else 1)
    for layer, reach in [(c, 128) for c in ir["convs"]] + [(ir["fc1"], limit)]:
        reach = max(abs(b) + reach * sum(map(abs, row)) for row, b in zip(layer["weights"], layer["bias"], strict=True))
        scale = layer["multiplier"] | layer["shift"] << 16
        for start in range(-reach, reach + 1, 1 << 20):
            values = np.arange(start, min(start + (1 << 20), reach + 1), dtype=np.int64)
            if (ARRAYS["rqnt8"](values, np.int64(scale)) != contract(values, layer["multiplier"], layer["shift"], 0)).any():
                return False
    return True


def random_streams(length, count=24):
    for seed in range(count):
        rng = random.Random(seed)
        yield rng.choices([range(-128, 128), (-128, 127), range(-8, 9), (0, 0, 0, 0, 127, -128)][seed % 4], k=length)


def counterexample(ir, image, loads, manifest, hops, limit, streams):
    """The first stream for which the image and the reference really differ: (input words, hop, expected, got), or None."""
    hop, size = image["hop"], len(ir["classes"]) + 2
    _, epoch_at, ranges = lower_v2.variant(ir, image["variant"], hop, hops, epoch_at=image["epoch_at"])
    for stream in streams:
        words = packed([stream[i] for start, end in ranges for i in range(start, end)])
        got, expected = simulated(loads, manifest, words, hops * limit).output, expected_words(ir, stream, hop, epoch_at)
        for h in range(hops):
            part = slice(h * size, (h + 1) * size)
            if got[part] != expected[part]:
                return words, h, expected[part], got[part]
    return None


def prove(ir, image, loads, manifest, hops=None, limit=LIMIT):
    """Returns (report, input words of a counterexample or None)."""
    hop, told = image["hop"], None
    hops = default_hops(ir, image, loads, manifest, limit) if hops is None else hops
    if not 1 <= hops <= 4096:
        raise ValueError("hops must be between 1 and 4096")
    report = {"result": "PROVEN", "hops": hops, "samples": hops * hop}
    tracer = Tracer(ir, image, loads, manifest, hops, limit)
    try:
        if not rounding_agrees(ir):
            raise Unsupported("RQNT8 and the rounding rule of the contract differ for a reachable accumulator")
        tracer.run()
    except (Differs, Unsupported, OverflowError) as error:
        report.update(result="NOT_PROVEN", reason=str(error), stopped={"hop": tracer.records, "pc": f"0x{tracer.machine.pc:x}"})
        told = getattr(error, "stream", None)
    report.update(instructions=tracer.steps, engine_jobs=tracer.bus.sequencer.jobs, terms=len(tracer.terms.low) - 1,
                  decisions_joined=tracer.joined, class_orders=tracer.orders, software_rounding=[
                      {"multiplier": multiplier, "shift": shift, "relu": relu, "factor": factor,
                       "accumulators_checked": sum(last - first for first, last in parts)}
                      for (_, factor, multiplier, shift, relu), parts in tracer.terms.checked.items() if parts])
    if report["result"] == "PROVEN":
        report["claim"] = (f"For each of the 2^{8 * hops * hop} input streams of {hops} hops, every output word equals the "
                           "reference (fault-nn/stream_v2.py), the sequencer reports no error and no weight or bias changes.")
        return report, None
    hops = min(hops, max(tracer.records + 3, (image["epoch_at"] or 0) + 1))
    streams = chain([told[:hops * hop]] if told else [], random_streams(hops * hop))
    found = counterexample(ir, image, loads, manifest, hops, limit, streams)
    if found is None:
        return report, None
    words, at, expected, got = found
    report.update(result="DIFFERS", counterexample={"hop": at, "expected": [f"{word:08x}" for word in expected],
                                                    "got": [f"{word:08x}" for word in got]})
    return report, words
