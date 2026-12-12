"""Functional simple ASIC bus, word-copy DMA and streaming DOT4 accelerator.

A successful job completes on the first read of its status. Requests to
owned memory and writes to busy job registers receive access errors. Cycles
and hardware arbitration are outside this functional model.
"""
from bus import BusAccessError, Ram
from custom import MASK, dot4

ENGINES = ("dma", "accelerator")
TRANSACTION_BUDGET = 16384


def overlaps(a, b):
    return max(a[0], b[0]) < min(a[0] + a[1], b[0] + b[1])


class WordBus:
    uart_tx_idle = True  # Functional TX writes complete immediately.

    def __init__(self, profile):
        self.mmio = profile["mmio"]
        regions = [(r["base"], r["base"] + r["size"]) for r in profile["memory_map"]
                   if r["name"] in {"DMEM", "scratch"}]
        self.memory = Ram(regions)
        self.ram = self.memory.words
        self.reset()

    def reset(self):
        self.jobs = {engine: {name: 0 for name in self.mmio["job_offsets"]} for engine in ENGINES}
        self.events = []
        self.accelerator_events = []
        self.output = {}
        self.stack_writes = []

    def job_register(self, addr):
        for engine in ENGINES:
            offset = addr - self.mmio[f"{engine}_base"]
            for name, register_offset in self.mmio["job_offsets"].items():
                if offset == register_offset:
                    return engine, name
        raise BusAccessError(f"unsupported MMIO word 0x{addr:08x}")

    def ranges(self, engine):
        regs = self.jobs[engine]
        length = 4 * regs["count"]
        if engine == "dma":
            return [(regs["src_a"], length), (regs["dst"], length)]
        return [(regs["src_a"], length), (regs["src_b"], length), (regs["dst"], 4)]

    def start(self, engine):
        regs = self.jobs[engine]
        regions = self.ranges(engine)
        other = "accelerator" if engine == "dma" else "dma"
        if not 1 <= regs["count"] <= 1024:
            cause = 1
        elif any(addr & 3 for addr, _ in regions):
            cause = 2
        elif any(not self.memory.covers(addr, length) for addr, length in regions):
            cause = 3
        elif any(overlaps(source, regions[-1]) for source in regions[:-1]):
            cause = 4
        elif (self.jobs[other]["status"] & 1
              and any(overlaps(a, b) for a in regions for b in self.ranges(other))):
            cause = 5
        else:
            cause = 0
        regs.update(status=(6 | (cause << 8)) if cause else 1, progress=0, fault_addr=0)

    def finish(self, engine):
        regs = self.jobs[engine]
        if len(self.events) + len(self.accelerator_events) + 2*regs["count"] + (engine == "accelerator") > TRANSACTION_BUDGET:
            raise ValueError("functional job trace transaction budget exceeded")
        if engine == "dma":
            for i in range(regs["count"]):
                src, dst = regs["src_a"] + 4*i, regs["dst"] + 4*i
                value = self.memory.read(src)
                self.memory.write(dst, value)
                self.events.extend([("read", src, value), ("write", dst, value)])
        else:
            total = 0
            for i in range(regs["count"]):
                a, b = regs["src_a"] + 4*i, regs["src_b"] + 4*i
                left, right = self.memory.read(a), self.memory.read(b)
                self.accelerator_events.extend([("read", a, left), ("read", b, right)])
                total = (total + dot4(left, right)) & MASK
            self.memory.write(regs["dst"], total)
            self.accelerator_events.append(("write", regs["dst"], total))
        regs.update(progress=regs["count"], status=2)

    def check_owner(self, addr, size):
        for engine in ENGINES:
            if self.jobs[engine]["status"] & 1 and any(
                    overlaps((addr, size), span) for span in self.ranges(engine)):
                raise BusAccessError(f"{engine} owns SRAM address 0x{addr:08x}")

    def read(self, addr, size=4):
        if self.memory.covers(addr, size):
            self.check_owner(addr, size)
            return self.memory.read(addr, size)
        if size != 4 or addr & 3:
            raise BusAccessError(f"unsupported MMIO read at 0x{addr:08x}")
        for name in ("program_status", "gpio_out"):
            if addr == self.mmio[name]:
                return self.output.get(name, 0)
        if addr == self.mmio["gpio_in"]:
            return 0
        if addr == self.mmio["uart_status"]:
            return int(self.uart_tx_idle)
        engine, name = self.job_register(addr)
        regs = self.jobs[engine]
        if name == "status" and regs["status"] & 1:
            self.finish(engine)
        return regs[name]

    def write(self, addr, value, size=4):
        if self.memory.covers(addr, size):
            self.check_owner(addr, size)
            self.memory.write(addr, value, size)
            if 0x10003c00 <= addr < 0x10004000:
                self.stack_writes.append((addr, value))
            return
        if size != 4 or addr & 3:
            raise BusAccessError(f"unsupported MMIO write at 0x{addr:08x}")
        for key, mask in (("program_status", MASK), ("gpio_out", 15), ("uart_data", 255)):
            if addr == self.mmio[key]:
                self.output[key] = value & mask
                return
        engine, name = self.job_register(addr)
        regs = self.jobs[engine]
        if regs["status"] & 1:
            raise BusAccessError(f"{engine} register write while busy")
        if name == "control":
            if value == self.mmio["job_control"]["start"]:
                self.start(engine)
            elif value == self.mmio["job_control"]["clear"]:
                regs.update(status=0, progress=0, fault_addr=0)
            elif value:
                raise BusAccessError(f"unsupported {engine} control")
        elif name in {"src_a", "dst", "count", "src_b"}:
            regs[name] = value
        else:
            raise BusAccessError(f"write to read-only {engine} register")
