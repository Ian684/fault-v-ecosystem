"""Bounded scripted debugging of a FaultSim firmware session."""
from collections import deque
import re

from bus import BusAccessError
from core import Machine
from soc import WordBus


def bounded(value, low, high):
    if type(value) is not int or not low <= value <= high:
        raise ValueError(f"expected integer in {low}..{high}")
    return value


def code_symbols(text):
    symbols = {}
    for line in text.splitlines():
        fields = line.split()
        if len(fields) != 3 or fields[1] not in ("T", "t"):
            continue
        address, _, name = fields
        decoded = bounded(int(address, 16), 0, 2**32 - 1)
        if name in symbols and decoded != symbols[name]:
            raise ValueError(f"ambiguous code symbol: {name}")
        symbols[name] = decoded
    return symbols


def code_listing(text, image, base):
    listing = {}
    for line in text.splitlines():
        match = re.fullmatch(r"\s*([0-9a-fA-F]+):\s+([0-9a-fA-F]{8})\s+(.+?)\s*", line)
        if match:
            address, word = (int(value, 16) for value in match.groups()[:2])
            offset = address - base
            if (address in listing or offset < 0 or offset & 3 or offset + 4 > len(image)
                    or int.from_bytes(image[offset:offset + 4], "little") != word):
                raise ValueError("disassembly address or instruction differs from the firmware")
            listing[address] = match[3]
    if not listing:
        raise ValueError("disassembly has no RV32 instruction rows")
    return listing


class DebugBus(WordBus):
    def __init__(self, profile):
        super().__init__(profile)
        self.access = None

    def read(self, addr, size=4):
        value = super().read(addr, size)
        self.access = {"kind": "read", "address": addr, "size": size, "value": value}
        return value

    def write(self, addr, value, size=4):
        super().write(addr, value, size)
        self.access = {"kind": "write", "address": addr, "size": size, "value": value}


def tracking(bus):
    """Record the last data access of any bus (the 2.0 bus included) for watchpoints."""
    read, write = bus.read, bus.write

    def traced_read(addr, size=4):
        value = read(addr, size)
        bus.access = {"kind": "read", "address": addr, "size": size, "value": value}
        return value

    def traced_write(addr, value, size=4):
        write(addr, value, size)
        bus.access = {"kind": "write", "address": addr, "size": size, "value": value}

    bus.access, bus.read, bus.write = None, traced_read, traced_write
    return bus


class Session:
    def __init__(self, image, base, profile, symbols, listing, factory=None):
        """factory(words, base) -> Machine replaces the v1 machine (the 2.0 target passes its own bus)."""
        self.factory = factory
        self.words = [int.from_bytes(image[i:i + 4], "little") for i in range(0, len(image), 4)]
        self.profile, self.base, self.symbols = profile, base, symbols
        self.listing = listing
        self.breakpoints, self.watchpoints = set(), set()
        self.budget = 1_000_000
        self.reset()

    def reset(self):
        self.machine = (self.factory(self.words, self.base) if self.factory
                        else Machine(self.words, DebugBus(self.profile), self.base))
        self.history = deque(maxlen=64)
        self.retirements = 0

    def address(self, value):
        if isinstance(value, str) and value in self.symbols:
            return self.symbols[value]
        if isinstance(value, str) and value.startswith("0x"):
            value = int(value, 16)
        return bounded(value, 0, 2**32 - 1)

    def code_address(self, value):
        address = self.address(value)
        if address & 3 or not self.base <= address < self.base + len(self.words) * 4:
            raise ValueError("address is outside the firmware instruction image or unaligned")
        return address

    def memory(self, address, size):
        memory = self.machine.bus.memory
        if not memory.covers(address, size):
            raise ValueError("memory inspection is limited to SRAM")
        data = []
        for index in range(address, address + size):
            try:
                data.append(memory.read(index, 1))
            except BusAccessError:
                raise
            except ValueError:
                data.append(None)
        return data

    def info(self):
        return {"pc": self.machine.pc, "halt": self.machine.halt, "retirements": self.retirements}

    def advance(self, limit, stop_at_breakpoint):
        for _ in range(limit):
            if self.machine.halt is not None:
                return {**self.info(), "reason": "halt"}
            if stop_at_breakpoint and self.machine.pc in self.breakpoints:
                return {**self.info(), "reason": "breakpoint"}
            if not self.budget:
                raise ValueError("debug session exceeded its cumulative step budget")
            self.budget -= 1
            self.machine.bus.access = None
            commit = self.machine.step()
            if commit is not None:
                pc, instruction, register, value, written = commit
                self.history.append({"pc": pc, "instruction": instruction, "rd": register,
                                     "value": value, "write": bool(written), "index": self.retirements})
                self.retirements += 1
            if self.machine.halt is not None:
                return {**self.info(), "reason": "halt"}
            event = self.machine.bus.access
            if event and any(event["kind"] == kind and event["address"] < addr + size
                             and addr < event["address"] + event["size"] for kind, addr, size in self.watchpoints):
                return {**self.info(), "reason": "watchpoint", "access": event}
        return {**self.info(), "reason": "budget" if stop_at_breakpoint else "step"}

    def command(self, command):
        operation = command["op"]
        if operation in ("run", "step"):
            limit = bounded(command.get("limit", 1 if operation == "step" else 4096), 1, 100_000)
            return self.advance(limit, operation == "run")
        if operation == "break":
            address = self.code_address(command["address"])
            self.breakpoints.add(address)
            return {"address": address}
        if operation == "clear_break":
            address = self.code_address(command["address"])
            self.breakpoints.discard(address)
            return {"address": address}
        if operation in ("watch", "clear_watch"):
            address = self.address(command["address"])
            kind = command.get("kind", "write")
            size = bounded(command.get("size", 1), 1, 256)
            if kind not in ("read", "write") or not self.machine.bus.memory.covers(address, size):
                raise ValueError("watchpoints require an SRAM range and read or write access")
            if operation == "watch":
                self.watchpoints.add((kind, address, size))
            else:
                self.watchpoints.discard((kind, address, size))
            return {"kind": kind, "address": address, "size": size}
        if operation == "registers":
            return {**self.info(), "registers": list(self.machine.registers)}
        if operation == "memory":
            address = self.address(command["address"])
            return {"address": address, "bytes": self.memory(address, bounded(command["size"], 1, 256))}
        if operation == "history":
            return {"commits": list(self.history)}
        if operation == "disassemble":
            address = self.code_address(command.get("address", self.machine.pc))
            count = bounded(command.get("count", 1), 1, 64)
            self.code_address(address + 4 * (count - 1))
            return {"instructions": [{"pc": pc, "word": self.words[(pc - self.base) // 4],
                                      "from_listing": self.listing.get(pc)}
                                     for pc in range(address, address + 4 * count, 4)]}
        if operation == "reset":
            self.reset()
            return self.info()
        if operation == "regions":
            return {"regions": self.profile["memory_map"]}
        raise ValueError(f"unsupported debug operation: {operation}")


def execute(image, base, profile, symbols, listing, commands, factory=None):
    if not isinstance(commands, list) or not 0 < len(commands) <= 256:
        raise ValueError("debug script must contain 1..256 commands")
    session = Session(image, base, profile, symbols, listing, factory)
    results = []
    for index, command in enumerate(commands):
        if not isinstance(command, dict) or not isinstance(command.get("op"), str):
            raise ValueError(f"invalid debug command at index {index}")
        try:
            result = session.command(command)
        except (KeyError, ValueError) as error:
            raise ValueError(f"debug command {index}: {error}") from error
        results.append({"op": command["op"], **result})
    return results
