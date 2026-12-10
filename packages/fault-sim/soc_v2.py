"""Functional bus of the Fault-V 2.0 board target for user firmware (fv2-pynq-k4_75).

Covers what the locked manifest declares for user firmware: DMEM, scratchpad, the program status word
and stream I/O (input FIFO read at +0x0, its level at +0x4, result write at +0x8). Reading an empty input
FIFO stalls in RTL until the host pushes a word; here no host is running, so it is reported as
`INPUT_EXHAUSTED`. The sequencer MMIO page and every address the manifest does not declare are
rejected (access fault), never approximated.
"""
from bus import BusAccessError, Ram


class InputExhausted(BusAccessError):
    pass


def regions(manifest):
    out = {}
    for name, (base, size) in manifest["abi"]["memory_map"].items():
        out[name] = (int(base, 16), size)
    return out


class V2Bus:
    def __init__(self, manifest, inputs=()):
        self.map = regions(manifest)
        self.memory = Ram([(base, base + size) for name, (base, size) in self.map.items()
                           if name in {"dmem", "scratchpad"}])
        self.inputs = list(inputs)
        self.consumed = 0
        self.output = []
        self.program_status = 0

    def load(self, base, words):
        for index, word in enumerate(words):
            self.memory.write(base + 4 * index, word, 4)

    def _stream(self, addr):
        base, size = self.map["stream_io"]
        return addr - base if base <= addr < base + size else None

    def read(self, addr, size=4):
        if self.memory.covers(addr, size):
            return self.memory.read(addr, size)
        if addr == self.map["program_status"][0] and size == 4:
            return self.program_status
        offset = self._stream(addr)
        if offset == 0 and size == 4:
            if self.consumed >= len(self.inputs):
                raise InputExhausted(f"stream input empty after {self.consumed} words")
            self.consumed += 1
            return self.inputs[self.consumed - 1] & 0xffffffff
        if offset == 4 and size == 4:
            return min(len(self.inputs) - self.consumed, 512)
        raise BusAccessError(f"undeclared or unsupported 2.0 read 0x{addr:08x}")

    def write(self, addr, value, size=4):
        if self.memory.covers(addr, size):
            return self.memory.write(addr, value, size)
        if addr == self.map["program_status"][0] and size == 4:
            self.program_status = value & 0xffffffff
            return None
        if self._stream(addr) == 8 and size == 4:
            self.output.append(value & 0xffffffff)
            return None
        raise BusAccessError(f"undeclared or unsupported 2.0 write 0x{addr:08x}")
