"""Clock of the 2.0 board target for compiled models: the cycle of every retired instruction.

Derived from fault_v_cpu, fv2_soc, fv2_mem, fv2_seq and fv2_dot_engine2 at hardware adf656b, as the board is built
(CPU_REQ_REG = CPU_REQ_DEC = 1, memory delay 1, one lane, queue of eight words):

- The CPU runs one instruction at a time. Each kind takes a fixed number of cycles, taken branches included.
- While the sequencer works it owns both memories. A load or store of the CPU waits until it is idle.
- The dot engine reads one word per cycle on port A: a bias, then the weights of one output. Results leave a pipeline of
  three cycles, or seven with requantization, into the queue. The queue writes a word in each cycle in which port A does
  not read the same 512-word bank, and the engine stops reading while the queue could overflow.

No time depends on a data value, only on addresses, sizes and the path of the program. Input words are ready when the
program reads them; how long they take to arrive is a property of the sensor. tests/run_v2_timed.py compares every
retirement with the RTL.
"""
from bisect import bisect_left
from collections import deque
from functools import lru_cache

from bus import BusAccessError
from core import Machine
from seq_v2 import DENSE_BUFFER, EPOCH, INPUT, ModelBus, Sequencer

CUSTOM_CYCLES = {(0, 1): 10, (1, 1): 10, (2, 1): 9, (3, 1): 9, (4, 1): 12, (6, 1): 11}     # (funct3, funct7); others 9
BRANCH_OR_ALU, PRODUCT, FENCE, LOAD, STORE = 6, 9, 5, 11, 10
MEMORY, ACCEPT = 7, 8            # cycles from the start of an instruction to its memory request and to its MMIO access
QUEUE, BANK_BITS = 8, 9
CHECK, DENSE, START, LEAVE = 3, 1, 4, 3     # sequencer states around a job; LEAVE follows the last write of the engine


@lru_cache(maxsize=1 << 14)
def engine_cycles(weights, step, biases, output, outputs, groups, requantize):
    """Cycles that the sequencer waits for one job of the engine."""
    delay = 7 if requantize else 3
    time = row = column = 0                                       # column 0 is the bias, column i the weight word i - 1
    queue, pipeline = deque(), deque()                            # banks of the waiting words; (cycle, output) on the way
    while True:
        if not queue and not pipeline and 0 < column < groups:    # nothing to write: only reads until the last one
            time, column = time + groups - column, groups
        reads = row < outputs and len(queue) + len(pipeline) < QUEUE
        bank = -1
        if reads:
            bank = (weights + row * step + column - 1 if column else biases + row) >> BANK_BITS
        if queue and queue[0] != bank:
            queue.popleft()
            if row == outputs and not queue and not pipeline:
                return time + LEAVE
        if pipeline and pipeline[0][0] == time:
            done = pipeline.popleft()[1]
            if not requantize:
                queue.append(output + done >> BANK_BITS)
            elif done % 4 == 3 or done == outputs - 1:
                queue.append(output + done // 4 >> BANK_BITS)
        if reads:
            column += 1
            if column > groups:
                pipeline.append((time + delay, row))
                row, column = row + 1, 0
        time += 1


class ClockedSequencer(Sequencer):
    """Also counts how long each command keeps the sequencer busy."""

    def __init__(self, *args):
        super().__init__(*args)
        self.cycles = 0

    def command(self, word):
        """Returns the busy cycles of the command."""
        operation, failed, self.cycles = word >> 20 & 3, self.cause, 0
        super().command(word)
        if operation == EPOCH:
            self.cycles = sum((frames * size >> 2) + 1 for _, frames, size in self.rings)
        elif operation == INPUT and not failed and self.cause in (0, 2):
            self.cycles = 1                                       # over before any instruction could notice
        elif not failed and self.cause in (1, 2, 3):              # a window that is not there, or a place that is not free
            self.cycles += CHECK
        return self.cycles

    def engine(self, entry, source, ring, output, requantize):
        cause = super().engine(entry, source, ring, output, requantize)
        self.cycles += (DENSE if entry[0] & 3 == DENSE_BUFFER else CHECK) + START
        self.cycles += 2 if cause else engine_cycles(*entry[3:6], output, entry[2] & 0x7FF, entry[2] >> 16, bool(requantize))
        return cause


class ClockedBus(ModelBus):
    def __init__(self, manifest, inputs=()):
        super().__init__(manifest, inputs)
        self.sequencer = ClockedSequencer(self.memory, self.map["dmem"][0], self.map["scratchpad"][0])
        self.start = 0                                            # first cycle of the current instruction
        self.free = 0                                             # first cycle in which the sequencer is idle again
        self.working = 0                                          # all busy cycles until now
        self.before = 0                                           # its status word while it works
        self.stamps, self.reads = [], []                          # cycles of the output words and of the input reads

    def wait(self, request):
        """The request that starts in this cycle of the instruction waits for the sequencer."""
        self.cost += max(0, self.free - self.start - request)

    def read(self, addr, size=4):
        value = super().read(addr, size)
        self.cost = LOAD
        if self.memory.covers(addr, size) or addr == self.map["program_status"][0]:
            self.wait(MEMORY)
        elif addr != self.map["stream_io"][0]:
            self.cost = LOAD - 1
            if self.page <= addr < self.page + 0x1000 and self.start + ACCEPT < self.free:
                if addr != self.page + 0x800:
                    raise BusAccessError("only the first status word is modelled while the sequencer works")
                value = self.before | 2
        else:
            self.reads.append(self.start + self.cost - 1)
        return value

    def write(self, addr, value, size=4):
        self.cost = STORE
        if self.page <= addr < self.page + 0x400:
            if self.start + ACCEPT < self.free:
                raise BusAccessError("the sequencer drops a configuration word while it works")
            self.cost = STORE - 1
        elif addr == self.page + 0x400:
            self.wait(ACCEPT)
            self.before = self.sequencer.status(0)
            if value >> 20 & 3 == EPOCH:
                self.before &= 0xFFFF0001                         # an epoch clears the error at once, the rest at its end
            busy = self.sequencer.command(value)
            self.working += busy
            self.free = self.start + self.cost - 1 + busy         # it works from the cycle after it took the command
            return
        elif self.memory.covers(addr, size) or addr == self.map["program_status"][0]:
            self.wait(MEMORY)
        else:
            self.cost = STORE - 1
        super().write(addr, value, size)
        if addr == self.map["stream_io"][0] + 8:
            self.stamps.append(self.start + self.cost - 1)


def cycles_of(word):
    """Cycles of an instruction that does not use the data bus."""
    opcode = word & 127
    if opcode == 0x0B:
        return CUSTOM_CYCLES.get((word >> 12 & 7, word >> 25), 9)
    if opcode == 0x33 and word >> 25 == 1:
        return PRODUCT
    return FENCE if opcode == 0x0F else BRANCH_OR_ALU


class ClockedMachine(Machine):
    """`cycle` is the first cycle of the next instruction; cycle 0 is the first one after reset."""

    def __init__(self, words, bus, base=0):
        super().__init__(words, bus, base, extensions={"zmmul"})
        self.cycle = 0

    def step(self):
        self.bus.start = self.cycle
        commit = super().step()
        if commit:
            self.cycle += self.bus.cost if commit[1] & 127 in (0x03, 0x23) else cycles_of(commit[1])
        return commit


def hop_times(bus, words):
    """For each finished hop of `words` output words: the cycle of its last word, the cycles that the whole hop takes when its
    input is there, and the cycles from its last input word to its last output word."""
    times, before = [], -1
    for first, end in zip(bus.stamps[::words], bus.stamps[words - 1::words]):
        last_input = bus.reads[bisect_left(bus.reads, first) - 1]
        times.append({"end": end, "hop": end - before, "after_input": end - last_input})
        before = end
    return times
