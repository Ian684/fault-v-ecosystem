"""Little-endian SRAM and the functional bus error boundary."""


class BusAccessError(ValueError):
    """The connected functional bus rejected an address or operation."""


class Ram:
    def __init__(self, regions):
        self.regions = tuple(regions)
        self.words = {}
        self.partial_masks = {}

    def covers(self, addr, size):
        for start, end in self.regions:
            if start <= addr and addr + size <= end:
                return True
        return False

    def _address(self, addr, size):
        if size not in (1, 2, 4) or addr % size or not self.covers(addr, size):
            raise BusAccessError(f"invalid SRAM access at 0x{addr:08x}, size {size}")
        return addr & ~3, (addr & 3) * 8, (1 << (size * 8)) - 1

    def read(self, addr, size=4):
        word, shift, mask = self._address(addr, size)
        requested = mask << shift
        if word not in self.words or self.partial_masks.get(word, 0xffffffff) & requested != requested:
            raise ValueError(f"uninitialized SRAM at 0x{addr:08x}, size {size}")
        return (self.words[word] >> shift) & mask

    def write(self, addr, value, size=4):
        word, shift, mask = self._address(addr, size)
        positioned = mask << shift
        before = self.words.get(word, 0)
        initialized = self.partial_masks.get(word, 0xffffffff if word in self.words else 0) | positioned
        self.words[word] = (before & ~positioned) | ((value & mask) << shift)
        if initialized != 0xffffffff:
            self.partial_masks[word] = initialized
        else:
            self.partial_masks.pop(word, None)
