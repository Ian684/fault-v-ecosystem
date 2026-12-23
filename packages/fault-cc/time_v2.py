"""The longest time that a compiled 2.0 image can take for a hop, for every input and however long it runs (`fv v2 time`).

A simulation shows the time of one stream. It misses two things: other branches for other data, and the divisions of the sample
counter, which take longer as the counter grows. This analysis runs the program once with *unknown* bits instead:

- A value is (known bits, mask of unknown bits, origin). Input words and everything that the engine writes are unknown. Values
  with one origin differ only by a known number, so a loop from n - 16 to n has a known length although n is unknown.
- A branch that unknown bits decide is followed on both sides to where they meet. The longer side counts, and what differs
  there is unknown from then on.
- After the first hop the state is made more general until one turn of the input ring leads back into it. Then the times of
  that turn hold for every later hop. The sample counter becomes unknown in this step.
- A division by a known number with an unknown dividend takes the longest time of libgcc's loop (`longest_division`).
- A sequencer command takes the longest time that it took in a simulation that fills every ring from each of its places.
  Its time depends on nothing else (v2_timed.py).

What does not fit ends with Unbounded, never with a guess. What has to be trusted: this module and the clock of v2_timed.py,
which tests/run_v2_timed.py compares with the RTL. The time counts from where the program could read its input: an input that
arrives later makes the hop later, not longer. An error of the sequencer ends the program; `fv v2 prove` shows that there is none.
"""
from math import gcd
import random

from core import LOADS, STORES, alu, fields, multiply
from custom import MASK, signed
from proof_terms import Unsupported
from prove_v2 import default_hops, meeting, packed
import lower_v2
from v2_timed import ACCEPT, LOAD, MEMORY, STORE, ClockedBus, ClockedMachine, ClockedSequencer, cycles_of, hop_times

UNKNOWN = (0, MASK, None)
LIMIT = 100_000_000                                        # instructions of the analysis
ROUNDS = 12                                                # turns of the input ring until the state must repeat
# libgcc's __udivsi3 (RV32, no divider): a0 = a0 / a1, a1 = a0 % a1; changes a2 and a3
DIVISION = tuple(int(word, 16) for word in """00058613 00050593 fff00513 02060c63 00100693 00b67a63 00c05863 00161613 00169693
    feb66ae3 00000513 00c5e663 40c585b3 00d56533 0016d693 00165613 fe0696e3 00008067""".split())
# libgcc's __modsi3, 52 bytes after the end of DIVISION: a0 = a0 % a1 with signs; changes a1, a2, a3, t0 and ra
REMAINDER = tuple(int(word, 16) for word in "00008293 0005ca63 00054c63 f79ff0ef 00058513 00028067 40b005b3 fe0558e3 40a00533 f61ff0ef 40b00533 00028067".split())


class Unbounded(ValueError):
    """The analysis has no bound for this image. This says nothing about the image."""


def longest_division(divisor):
    """Cycles of DIVISION, from its first instruction to its return, that no 32-bit dividend exceeds."""
    if not divisor:
        return 5 * 6
    shifts = 32 - divisor.bit_length()                     # the divisor moves up until its top bit is used, then down again
    return 6 * (6 + 4 * shifts + 1 + 1 + 6 * (shifts + 1) + 1)


# ----- values with unknown bits; an unknown bit is 0 in the first part
def known(number):
    return number & MASK, 0, None


def limits(value, is_signed):
    bits, unknown, _ = value
    if is_signed:                                          # with the sign bit turned over, signed words order like unsigned ones
        low, high = (bits, bits | unknown) if not unknown >> 31 else (bits | 1 << 31, bits | unknown & MASK >> 1)
        return low ^ 1 << 31, high ^ 1 << 31
    return bits, bits | unknown


def less(a, b, is_signed):
    """Is a < b? None if the unknown bits decide."""
    (low_a, high_a), (low_b, high_b) = limits(a, is_signed), limits(b, is_signed)
    return True if high_a < low_b else False if low_a >= high_b else None


def equal(a, b):
    if (a[0] ^ b[0]) & ~(a[1] | b[1]):
        return False
    if a[2] and b[2] and a[2][0] == b[2][0]:
        return a[2][1] == b[2][1]
    return None if a[1] | b[1] else True


def operate(f3, a, b, alternate=False):
    """alu() of core.py on values with unknown bits."""
    (x, p, origin), (y, q, other) = a, b
    if not p | q:
        return known(alu(f3, x, y, alternate))
    if f3 == 0:
        if q:                                              # only n + 3 and n - 3 keep the origin of n, and 3 + n
            origin = (other[0], other[1] + x & MASK) if other and not p and not alternate else None
        elif origin:
            origin = origin[0], alu(0, origin[1], y, alternate) & MASK
        if alternate:                                      # x - y = x + ~y + 1
            y = ~(y | q) & MASK
        least, most = x + y + alternate, (x | p) + (y | q) + alternate
        unknown = (p | q | least ^ x ^ y ^ most ^ (x | p) ^ (y | q)) & MASK             # where the carries can differ
        return least & ~unknown & MASK, unknown, origin
    if f3 in (2, 3):
        found = less(a, b, f3 == 2)
        return (0, 1, None) if found is None else known(found)
    if f3 == 4:
        return (x ^ y) & ~(p | q), p | q, None
    if f3 == 6:
        return x | y, (p | q) & ~(x | y), None
    if f3 == 7:
        return x & y, (p | q) & (x | p) & (y | q), None
    if q:
        return UNKNOWN
    return alu(f3, x, y, alternate) & MASK, alu(f3, p, y, alternate) & MASK, None


def together(a, b):
    """What is known of a value that is a or b."""
    unknown = a[1] | b[1] | a[0] ^ b[0]
    return a[0] & ~unknown, unknown, a[2] if a[2] == b[2] else None


def widened(before, value):
    """together(), and the bits above the lowest bit that changed are unknown too. A counter would need one round for each bit."""
    bits, unknown, origin = together(before, value)
    changed = unknown & ~before[1]
    unknown |= MASK & -(changed & -changed)
    return bits & ~unknown, unknown, origin


def covers(general, special):
    return not special[1] & ~general[1] and not (general[0] ^ special[0]) & ~general[1]


# ----- what a simulation can tell because it does not depend on data
class NotingSequencer(ClockedSequencer):
    """Notes the longest time of each command and every word that the engine writes."""

    def __init__(self, *args):
        super().__init__(*args)
        self.longest, self.written = {}, set()

    def command(self, word):
        busy = super().command(word)
        self.longest[word >> 16] = max(busy, self.longest.get(word >> 16, 0))
        return busy

    def engine(self, entry, source, ring, output, requantize):
        outputs = entry[2] & 0x7FF
        self.written.update(range(output, output + (outputs + 3 >> 2 if requantize else outputs)))
        return super().engine(entry, source, ring, output, requantize)


def simulated(image, loads, manifest, hops, feed):
    """The bus after `hops` hops, the hops after which the program is back at one place of the input ring, and the registers and
    memory words that still differ after one such turn. The stream is random; no time of a command depends on it."""
    bus = ClockedBus(manifest, packed(random.Random(0).choices(range(-128, 128), k=feed)))
    bus.sequencer = NotingSequencer(bus.memory, bus.map["dmem"][0], bus.map["scratchpad"][0])
    code = bus.map["dmem"][0]
    for addr, word in loads:
        if addr >= code:
            bus.memory.write(addr, word)
    machine = ClockedMachine([word for addr, word in loads if addr < code], bus)
    size, states = len(image["classes"]) + 2, []
    for _ in range(LIMIT):
        if machine.step() is None:
            break
        if len(bus.output) == size and not states:
            turn = bus.sequencer.rings[0][1] // gcd(bus.sequencer.rings[0][1], image["hop"])
            states = [None]
        if states and len(states) < 3 and len(bus.output) == (hops - 1 - turn * (2 - len(states))) * size:
            states.append((list(machine.registers), dict(bus.memory.words)))
    if machine.halt is None or machine.halt[0] != 6 or bus.sequencer.cause or len(bus.output) != hops * size:
        raise Unbounded(f"the simulation of {hops} hops did not end as it should: halt {machine.halt}")
    (registers, memory), (later_registers, later_memory) = states[1:]
    return (bus, turn, {i for i, value in enumerate(registers) if value != later_registers[i]},
            {word for word, value in later_memory.items() if value != memory.get(word)})


# ----- the program with unknown bits
class Walk:
    """One way through the program. `cycle` is an upper bound of the first cycle of the next instruction."""

    def __init__(self, image, loads, bus):
        self.map, self.page, self.regions = bus.map, bus.page, bus.memory
        code = self.map["dmem"][0]
        self.words = tuple(word for addr, word in loads if addr < code)
        self.memory = {addr: known(word) for addr, word in loads if addr >= code}
        self.longest = bus.sequencer.longest
        self.engine_words = {bus.sequencer.byte_address(word) for word in bus.sequencer.written}
        self.registers = [known(0)] * 32
        self.pc = self.cycle = self.free = self.steps = self.origins = 0
        self.idle = True                                   # the program knows that the sequencer is idle
        self.size, self.outputs = len(image["classes"]) + 2, 0
        self.last_read = None
        self.meetings, self.inside, self.undo = {}, 0, None

    # ----- memory
    def load(self, addr, f3):
        size, extends = LOADS[f3]
        if addr % size:
            raise Unbounded(f"a load from 0x{addr:08x}")
        value = UNKNOWN if addr & ~3 in self.engine_words else self.memory.get(addr & ~3, UNKNOWN)
        if size == 4:
            return value
        shift, bits = 8 * (addr & 3), 8 * size
        parts = (part >> shift & (1 << bits) - 1 for part in value[:2])
        if extends:                                        # an unknown sign makes every bit above it unknown
            parts = (signed(part, bits) & MASK for part in parts)
        return *parts, None

    def store(self, addr, size, value):
        if addr % size:
            raise Unbounded(f"a store to 0x{addr:08x}")
        word, shift, mask = addr & ~3, 8 * (addr & 3), (1 << 8 * size) - 1
        if word in self.engine_words:
            return                                         # stays unknown
        old = self.memory.get(word, UNKNOWN)
        if self.undo is not None:
            self.undo.setdefault(word, old)
        if size < 4:
            value = *(before & ~(mask << shift) | (new & mask) << shift for before, new in zip(old[:2], value)), None
        self.memory[word] = value

    # ----- one instruction
    def named(self, number):
        """A register; if it is unknown, it has an origin from now on."""
        bits, unknown, origin = self.registers[number]
        if unknown and not origin:
            self.origins += 1
            self.registers[number] = bits, unknown, (self.origins, 0)
        return self.registers[number]

    def step(self):
        """Run one instruction. A branch that unknown bits decide is returned as its two next places."""
        pc, words = self.pc, self.words
        if pc & 3 or not 0 <= pc >> 2 < len(words):
            raise Unbounded(f"the program leaves its code at 0x{pc:x}")
        self.steps += 1
        if self.steps > LIMIT:
            raise Unbounded(f"no end within {LIMIT} instructions")
        word, registers = words[pc >> 2], self.registers
        opcode, f3, f7, rd, rs1, rs2, immediate = fields(word)
        a, b = self.named(rs1), registers[rs2]
        after, value = pc + 4, None
        if opcode == 0x63:
            delta = word >> 31 << 12 | (word >> 7 & 1) << 11 | (word >> 25 & 63) << 5 | (word >> 8 & 15) << 1
            holds = equal(a, b) if f3 < 2 else less(a, b, f3 < 6)
            self.cycle += cycles_of(word)
            target = pc + signed(delta, 13) & MASK
            if holds is None:
                return target, after
            self.pc = target if holds != f3 & 1 else after
            return None
        if opcode in (0x03, 0x23):
            value = self.access(opcode == 0x03, f3, operate(0, a, known(immediate if opcode == 0x03 else signed(f7 << 5 | rd, 12))), b)
            if opcode == 0x23:
                rd = 0
        else:
            if opcode in (0x6F, 0x67):
                value = known(after)
                if opcode == 0x6F:
                    delta = word >> 31 << 20 | (word >> 12 & 255) << 12 | (word >> 20 & 1) << 11 | (word >> 21 & 1023) << 1
                    after = pc + signed(delta, 21) & MASK
                else:
                    if a[1]:
                        raise Unbounded("a jump to an unknown place")
                    after = a[0] + immediate & MASK & ~1
            elif opcode in (0x17, 0x37):
                value = known((pc if opcode == 0x17 else 0) + (word & 0xFFFFF000))
            elif opcode == 0x13:
                value = operate(f3, a, known(rs2 if f3 in (1, 5) else immediate), f3 == 5 and f7 == 32)
            elif opcode == 0x33 and f7 in (0, 32):
                value = operate(f3, a, b, f7 == 32)
            elif opcode == 0x33 and f7 == 1 and f3 < 4:
                unknown = a[1] | b[1]                      # of a low product the bits below the lowest unknown one are known
                low = MASK if not unknown else (unknown & -unknown) - 1 if f3 == 0 else 0
                value = multiply(f3, a[0], b[0]) & low, MASK & ~low, None
            elif opcode == 0x0B:
                value = UNKNOWN
            elif opcode != 0x0F:
                raise Unbounded(f"the program stops at 0x{pc:x}")
            self.cycle += cycles_of(word)
        if rd and value is not None:
            registers[rd] = value
        self.pc = after
        if opcode == 0x6F and registers[10][1]:
            self.divide()
        return None

    def divide(self):
        """After a jump: is this the start of a division with an unknown dividend? Then take its longest time."""
        at, words = self.pc >> 2, self.words
        remainder = words[at:at + len(REMAINDER)] == REMAINDER and words[at - 31:at - 31 + len(DIVISION)] == DIVISION
        if not remainder and words[at:at + len(DIVISION)] != DIVISION:
            return
        divisor, back = self.registers[11], self.registers[1]
        if divisor[1] or back[1] or remainder and divisor[0] >> 31:
            raise Unbounded("a division by an unknown number")
        self.cycle += longest_division(divisor[0]) + 7 * 6 * remainder
        for register in (10, 11, 12, 13) + (1, 5) * remainder:
            self.registers[register] = UNKNOWN
        self.pc = back[0]

    def access(self, reading, f3, addr, value):
        """A load or store: its result and its time."""
        if f3 not in (LOADS if reading else STORES):
            raise Unbounded("an access that the CPU does not have")
        start, (addr, unknown, _) = self.cycle, addr
        if unknown:                                        # it is in a memory, or it would end the program
            if not reading:
                raise Unbounded("a store to an unknown place")
            self.cycle += LOAD
            self.waited(start)
            return UNKNOWN
        if self.regions.covers(addr, LOADS[f3][0] if reading else STORES[f3]):
            self.cycle += LOAD if reading else STORE
            self.waited(start)
            return self.load(addr, f3) if reading else self.store(addr, STORES[f3], value)
        stream, status = self.map["stream_io"][0], self.page + 0x800
        if f3 != 2:
            raise Unbounded(f"a part of the register 0x{addr:08x}")
        if reading and addr == stream:
            self.cycle += LOAD
            self.last_read = start
            return UNKNOWN
        if reading and addr == status:
            self.cycle += LOAD - 1
            self.idle = start + ACCEPT >= self.free
            return 0 if self.idle else 2, MASK & ~6, None  # bit 1: busy, bit 2: an error, which would end the program
        if not reading and self.page <= addr < self.page + 0x400:
            self.quiet()
            self.cycle += STORE - 1
            return None
        if not reading and addr == self.page + 0x400:
            self.quiet()
            if value[1] >> 16 or value[0] >> 16 not in self.longest:
                raise Unbounded("a command that the simulation did not see")
            self.cycle += STORE
            self.free, self.idle = self.cycle - 1 + self.longest[value[0] >> 16], False
            return None
        if not reading and addr == stream + 8:
            if self.inside:
                raise Unbounded("an output on one side of a decision")
            self.cycle += STORE - 1
            self.outputs += 1
            return None
        raise Unbounded(f"the register 0x{addr:08x}")

    def waited(self, start):
        """An access to a memory waits for the sequencer."""
        self.cycle += max(0, self.free - start - MEMORY)

    def quiet(self):
        """The two sides of a decision, and a new command, need a sequencer that is known to be idle: only then does the time that
        follows not depend on how long it takes to get here."""
        if not self.idle:
            raise Unbounded("the program does not wait for the sequencer")

    # ----- decisions
    def advance(self):
        """One instruction, or a decision with both its sides."""
        ways = self.step()
        if ways is None:
            return
        self.quiet()
        branch = self.pc
        try:
            place = meeting(self.words, branch, self.meetings)
        except Unsupported as error:
            raise Unbounded(str(error)) from None
        registers, start, outer, ends = list(self.registers), self.cycle, self.undo, []
        self.inside += 1
        for way in ways:
            self.pc, self.registers, self.cycle, self.undo = way, list(registers), start, {}
            while self.pc != place:
                self.advance()
            self.quiet()
            ends.append((self.cycle, self.registers, {word: self.memory[word] for word in self.undo}))
            for word, old in self.undo.items():
                self.memory[word] = old
        self.inside -= 1
        self.undo = outer
        (time, one, stores), (other_time, other, other_stores) = ends
        self.cycle = max(time, other_time)
        self.registers = [together(a, b) for a, b in zip(one, other)]
        for word in stores.keys() | other_stores.keys():
            old = self.memory[word]
            if self.undo is not None:
                self.undo.setdefault(word, old)
            self.memory[word] = together(stores.get(word, old), other_stores.get(word, old))

    def hop(self):
        """Run to the last output word of the hop: (cycles of the hop, cycles from the start of its last input read)."""
        start, end, self.last_read = self.cycle, self.outputs + self.size, None
        while self.outputs < end:
            self.advance()
        self.quiet()
        if self.last_read is None:
            raise Unbounded("a hop without input")
        return self.cycle - start, self.cycle - self.last_read


def bound(ir, image, loads, manifest):
    """Report of the longest times in cycles, or Unbounded."""
    if image["variant"] in ("epoch", "dense"):
        raise Unbounded("the hops of the test variants epoch and dense do not repeat")
    hop = image["hop"]
    hops = default_hops(ir, image, loads, manifest, LIMIT)
    _, _, ranges = lower_v2.variant(ir, image["variant"], hop, hops, epoch_at=image["epoch_at"])
    bus, turn, registers, words = simulated(image, loads, manifest, hops, sum(end - start for start, end in ranges))
    seen = hop_times(bus, len(image["classes"]) + 2)
    walk = Walk(image, loads, bus)
    first = walk.hop()
    # What the simulation saw change is unknown at once. That only saves rounds: the last round proves that the state repeats.
    walk.registers = [UNKNOWN if i in registers else value for i, value in enumerate(walk.registers)]
    walk.memory.update(dict.fromkeys(words, UNKNOWN))
    for rounds in range(1, ROUNDS + 1):
        walk.registers = [(*value[:2], None) for value in walk.registers]              # no relation is taken over from a hop
        walk.memory = {word: (*value[:2], None) for word, value in walk.memory.items()}
        at, registers, memory = walk.pc, list(walk.registers), dict(walk.memory)
        times = [walk.hop() for _ in range(turn)]
        if walk.pc != at:
            raise Unbounded("the hops do not end at one place")
        pairs = list(zip(registers, walk.registers)) + [(memory.get(word, UNKNOWN), value) for word, value in walk.memory.items()]
        if all(covers(before, value) for before, value in pairs):
            break
        join = together if rounds < 4 else widened
        walk.registers = [join(a, b) for a, b in zip(registers, walk.registers)]
        walk.memory = {word: join(memory.get(word, UNKNOWN), value) for word, value in walk.memory.items()}
    else:
        raise Unbounded("the state of the program does not repeat")
    longest = [max(pair) for pair in zip(*times)]
    return {"first_hop": first[0], "hop": longest[0], "after_input": max(longest[1], first[1]), "ring_turn": turn, "rounds": rounds,
            "simulated": {"hops": hops, "hop": max(time["hop"] for time in seen[1:]),
                          "after_input": max(time["after_input"] for time in seen)}}


def report(ir, image, loads, manifest, sample_rate=None):
    """The bound in cycles and milliseconds, and whether the program keeps up with a sensor."""
    clock = manifest["board"]["fclk0_mhz"]
    try:
        found = bound(ir, image, loads, manifest)
    except Unbounded as error:
        return {"result": "NOT_BOUNDED", "reason": str(error)}
    answer = {"result": "BOUNDED", "clock_mhz": clock, "longest_cycles": found,
              "longest_ms": {name: round(found[name] / clock / 1000, 4) for name in ("first_hop", "hop", "after_input")}}
    if sample_rate is not None:
        available = image["hop"] / sample_rate * 1000
        needed = found["hop"] / clock / 1000
        answer["sensor"] = {"sample_rate": sample_rate, "hop_ms": round(available, 4), "in_time": needed <= available,
                            "load_percent": round(100 * needed / available, 2),
                            "highest_sample_rate": int(image["hop"] * clock * 1e6 // found["hop"])}
    return answer
