"""Functional ASIC word-bus model for bytecode bring-up.

DMA completes at the first status read. Comparison uses observable transactions
and terminal state; instruction counts and hardware timing are separate.
"""


class WordBus:
    def __init__(self, profile):
        self.mmio = profile["mmio"]
        self.regions = [(r["base"], r["base"] + r["size"]) for r in profile["memory_map"]
                        if r["name"] in {"DMEM", "scratch"}]
        self.ram = {}
        self.reset()

    def reset(self):
        self.registers = {name: 0 for name in self.mmio["job_offsets"]}
        self.active = False
        self.events = []
        self.output = {}
        self.stack_writes = []

    def valid_region(self, addr, length):
        return any(start <= addr and addr + length <= end for start, end in self.regions)

    def job_register(self, addr):
        offset = addr - self.mmio["dma_base"]
        for name, register_offset in self.mmio["job_offsets"].items():
            if offset == register_offset:
                return name
        raise ValueError(f"unsupported DMA word 0x{addr:08x}")

    def dma_copy(self):
        regs = self.registers
        src, dst, count = (regs[key] for key in ("src_a", "dst", "count"))
        length = 4 * count
        cause = 0
        if not 1 <= count <= 1024:
            cause = 1
        elif (src | dst) & 3:
            cause = 2
        elif not (self.valid_region(src, length) and self.valid_region(dst, length)):
            cause = 3
        elif max(src, dst) < min(src + length, dst + length):
            cause = 4
        if cause == 0:
            for offset in range(0, length, 4):
                value = self.ram[src + offset]
                self.ram[dst + offset] = value
                self.events.extend([("read", src + offset, value), ("write", dst + offset, value)])
            regs["progress"] = count
        regs["status"] = 2 | ((cause << 8) | 4 if cause else 0)
        self.active = False

    def read(self, addr):
        if addr & 3:
            raise ValueError(f"unaligned word read at 0x{addr:08x}")
        if self.valid_region(addr, 4):
            # A cold SRAM word is undefined until the firmware writes it.
            return self.ram[addr]
        name = self.job_register(addr)
        if name == "status" and self.active:
            self.dma_copy()
        return self.registers[name]

    def write(self, addr, value):
        if addr & 3:
            raise ValueError(f"unaligned word write at 0x{addr:08x}")
        if self.valid_region(addr, 4):
            self.ram[addr] = value
            if 0x10003c00 <= addr < 0x10004000:
                self.stack_writes.append((addr, value))
            return
        for key in ("program_status", "gpio_out", "uart_data"):
            if addr == self.mmio[key]:
                self.output[key] = value
                return
        name = self.job_register(addr)
        if self.active:
            raise ValueError("DMA register write while busy")
        if name == "control":
            if value == self.mmio["job_control"]["start"]:
                self.registers.update(status=1, progress=0, fault_addr=0)
                self.active = True
            elif value == self.mmio["job_control"]["clear"]:
                self.registers.update(status=0, progress=0, fault_addr=0)
            else:
                raise ValueError("unsupported DMA control")
        elif name in {"src_a", "dst", "count", "src_b"}:
            self.registers[name] = value
        else:
            raise ValueError("write to read-only DMA register")
