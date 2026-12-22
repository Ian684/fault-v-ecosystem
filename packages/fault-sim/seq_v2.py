"""Functional model of the 2.0 streaming sequencer and its dot engine, for compiled models (SEQ_CERT = 0).

Written from fv2_seq.sv, fv2_ring_chk.sv and fv2_dot_engine2.sv of hardware f7272017. Every register keeps only the bits
that the RTL stores, and every check that the RTL makes is made here in the same order with the same cause. A command
acts at once: there are no cycles, so reading the cycle counter faults like every register that is not modelled (cancel,
certified head, H2T context), instead of returning an invented value. So does a configuration that the RTL does not check
and that would touch memory which is not there.
"""
from operator import mul

from bus import BusAccessError
from custom import execute_custom, signed
from soc_v2 import V2Bus

RINGS, ENTRIES, INDEX = 5, 8, 0xFFFF
EPOCH, INPUT, RUN = 0, 1, 2                        # the fourth command is RELEASE
CONV, DENSE_RING, DENSE_BUFFER = 0, 1, 2           # the fourth kind is the certified head
STALE, OVERWRITE, ALIGN, ENGINE, BAD_COMMAND = 1, 2, 3, 4, 5
CAUSES = (None, "STALE", "OVERWRITE", "ALIGN", "ENGINE", "BADCMD")
LENGTH, RANGE, OVERLAP = 1, 2, 3                   # engine causes
SPACE = 1 << 13                                    # engine word addresses
RING_MASKS = (SPACE - 1, 0x7FFF, 0xFF)
ENTRY_MASKS = (0x7FFF, 0xFFFFFF, 0x7FF07FF, SPACE - 1, SPACE - 1, SPACE - 1, 0x1FFFFF, (SPACE - 1) * 0x10001)


class Sequencer:
    def __init__(self, memory, dmem, scratchpad):
        self.memory, self.bases = memory, (dmem, scratchpad)
        self.rings = [[0, 0, 0] for _ in range(RINGS)]            # first word, frames, bytes in a frame
        self.entries = [[0] * 8 for _ in range(ENTRIES)]
        self.valid = set()
        self.newest, self.released, self.slot = [INDEX] * RINGS, [0] * RINGS, [0] * RINGS
        self.started = False
        self.cause = self.engine_cause = self.epoch = self.jobs = 0

    def configure(self, address, value):
        if address < 0x40:
            ring, field = divmod(address, 4)
            if ring < RINGS and field < 3:
                self.rings[ring][field] = value & RING_MASKS[field]
        elif address < 0x80:
            entry, field = divmod(address - 0x40, 8)
            self.entries[entry][field] = value & ENTRY_MASKS[field]
            if field == 0:
                self.valid.add(entry)

    def status(self, address):
        if address == 0:
            return (self.epoch << 16 | self.engine_cause << 8 | self.cause << 4 | (self.cause != 0) << 2
                    | self.started)
        if address == 1:
            return self.jobs
        raise BusAccessError(f"sequencer status {address} is not modelled")

    def command(self, word):
        operation, target, argument = word >> 20 & 3, word >> 16 & 15, word & INDEX
        if operation == EPOCH:
            for base, frames, size in self.rings:
                self.store(base, [0] * (frames * size >> 2))
            self.newest, self.released = [INDEX] * RINGS, [0] * RINGS
            self.slot = [max(frames - 1, 0) for _, frames, _ in self.rings]
            self.started, self.epoch = True, self.epoch + 1 & INDEX
            self.cause = self.engine_cause = 0
        elif self.cause:
            pass                                                  # an error stays until the next EPOCH
        elif not self.started or target >= (ENTRIES if operation == RUN else RINGS):
            self.cause = BAD_COMMAND
        elif operation == INPUT:
            self.cause = self.arrive(target, argument)
        elif operation == RUN:
            self.cause = self.run(target, argument)
        else:
            self.released[target] = argument

    def arrive(self, ring, count):
        frames = self.rings[ring][1]
        if frames == 0:
            return BAD_COMMAND
        if count > frames or self.overwrites(ring, self.newest[ring] + count & INDEX):
            return OVERWRITE
        self.newest[ring] = self.newest[ring] + count & INDEX
        self.slot[ring] = (self.slot[ring] + count) % frames
        return 0

    def overwrites(self, ring, frame):
        """Would this frame take the place of one that its reader has not released?"""
        ahead = frame - self.released[ring] & INDEX
        return ahead < 0x8000 and ahead >= self.rings[ring][1]

    def run(self, number, end):
        entry = self.entries[number]
        kind, source, target = entry[0] & 3, entry[0] >> 2 & 7, entry[0] >> 5 & 7
        taps, stride = entry[1] & 0xFFFF, entry[1] >> 16
        if number not in self.valid or kind > DENSE_BUFFER:
            return BAD_COMMAND
        if max(source, target) >= RINGS:
            raise BusAccessError(f"sequencer entry {number} uses a ring that does not exist")
        if kind == DENSE_BUFFER:
            return self.engine(entry, entry[7] >> 16, None, entry[7] & SPACE - 1, entry[0] >> 9 & 1)
        if kind == DENSE_RING:
            first = self.newest[source] - (taps - 1) & INDEX
            return (self.window(source, first, taps, entry, entry[7] & SPACE - 1, entry[0] >> 9 & 1)
                    or self.release(source, first + stride))
        frame = self.newest[target] + 1 & INDEX
        if end - frame & 0x8000:
            return BAD_COMMAND
        while frame != end:
            first = frame * stride + stride - taps & INDEX
            base, frames, size = self.rings[target]
            slot = 0 if self.slot[target] + 1 == frames else self.slot[target] + 1
            if self.position(source, first, taps) is None:
                return STALE
            if self.overwrites(target, frame):
                return OVERWRITE
            if slot * size % 4:
                return ALIGN
            cause = self.window(source, first, taps, entry, base + (slot * size >> 2), 1)
            if cause:
                return cause
            self.newest[target], self.slot[target] = frame, slot
            self.release(source, first + stride)
            frame = frame + 1 & INDEX
        return 0

    def release(self, ring, frame):
        self.released[ring] = frame & INDEX
        return 0

    def position(self, ring, first, count):
        """Slot of the first frame of a window, or None if one of its frames is not in the ring."""
        frames = self.rings[ring][1]
        age = self.newest[ring] - first & INDEX
        if (self.newest[ring] - (first + count - 1) & INDEX) >= 0x8000 or age >= frames:
            return None
        return (self.slot[ring] - age) % frames

    def window(self, ring, first, count, entry, output, requantize):
        slot = self.position(ring, first, count)
        base, frames, size = self.rings[ring]
        if slot is None:
            return STALE
        if slot * size % 4:
            return ALIGN
        words = frames * size >> 2
        return self.engine(entry, base + (slot * size >> 2), (base + words, words), output, requantize)

    def engine(self, entry, source, ring, output, requantize):
        outputs, groups = entry[2] & 0x7FF, entry[2] >> 16
        weights, step, biases = entry[3:6]
        written = outputs + 3 >> 2 if requantize else outputs
        self.jobs += 1
        read = [(weights, weights + (outputs - 1) * step + groups), (biases, biases + outputs),
                (ring[0] - ring[1], ring[0]) if ring else (source, source + groups)]
        if not (0 < groups <= 1024 and 0 < outputs <= 1024):
            self.engine_cause = LENGTH
        elif (max(end for _, end in read) > SPACE or output + written > SPACE
              or ring and not (read[2][0] <= source < ring[0] and groups <= ring[1])):
            self.engine_cause = RANGE
        elif any(output < end and start < output + written for start, end in read):
            self.engine_cause = OVERLAP
        else:
            before_end = min(groups, ring[0] - source) if ring else groups
            vector = self.load(source, before_end) + self.load(read[2][0], groups - before_end)
            values = [int.from_bytes(self.load(biases + i, 1), "little", signed=True)
                      + sum(map(mul, memoryview(self.load(weights + i * step, groups)).cast("b"),
                                memoryview(vector).cast("b"))) for i in range(outputs)]
            if requantize:
                scale, relu = entry[6], entry[0] >> 8 & 1
                values = [signed(execute_custom("RQNT8", value & 0xFFFFFFFF, scale, 0), 8) for value in values]
                packed = bytes((max(value, 0) if relu else value) & 0xFF for value in values).ljust(4 * written, b"\0")
                values = [int.from_bytes(packed[i:i + 4], "little") for i in range(0, len(packed), 4)]
            self.store(output, values)
            return 0
        return ENGINE

    def byte_address(self, word):
        return self.bases[word >> 12] + 4 * (word & 0xFFF)

    def load(self, word, count):
        return b"".join(self.memory.read(self.byte_address(word + i)).to_bytes(4, "little") for i in range(count))

    def store(self, word, values):
        for i, value in enumerate(values):
            self.memory.write(self.byte_address(word + i), value)


class ModelBus(V2Bus):
    """The user-firmware bus plus the sequencer page: what the firmware of a compiled model needs."""

    def __init__(self, manifest, inputs=()):
        super().__init__(manifest, inputs)
        self.page = self.map["sequencer_mmio"][0]
        self.sequencer = Sequencer(self.memory, self.map["dmem"][0], self.map["scratchpad"][0])

    def read(self, addr, size=4):
        if self.page + 0x800 <= addr < self.page + 0xC00 and size == 4:
            return self.sequencer.status(addr - self.page - 0x800 >> 2)
        return super().read(addr, size)

    def write(self, addr, value, size=4):
        if self.page <= addr < self.page + 0x400 and size == 4:
            self.sequencer.configure(addr - self.page >> 2, value)
        elif addr == self.page + 0x400 and size == 4:
            self.sequencer.command(value)
        else:
            super().write(addr, value, size)


def hop_records(words, labels):
    """The firmware's output: per hop 0xF2000000 | hop, one signed logit for each class, the class number."""
    size, hops = len(labels) + 2, []
    for start in range(0, len(words) - size + 1, size):
        header, *logits, best = words[start:start + size]
        if header >> 24 != 0xF2 or best >= len(labels):
            raise ValueError(f"output word {start} does not start a hop record: {header:08x}")
        hops.append({"hop": header & 0xFFFFFF, "logits": [signed(value, 32) for value in logits], "class": labels[best]})
    return hops
