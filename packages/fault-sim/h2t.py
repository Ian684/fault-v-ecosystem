"""Functional model of the H2T core (Fault-V 2.0 with traps), from v2/spec/h2t_arch.md (hardware 80e8693).

Section 2 items 3-6 are outside this CPU oracle. There is no engine, CERT pipeline or
layer RAM. SequencerBus supplies status and completion events, never descriptor results.

What it adds to the H2 core model (`core.Machine`, reused unchanged for decoding and execution):
- M and U privilege; precise exceptions (spec §4) with mepc/mcause/mtval; `ecall`, `ebreak`, `mret`, `wfi`.
- The M-mode CSR set of spec §3, including mfvhalt (0x7C0) HALT_ON_TRAP = 1 at reset: while it is set every
  exception halts exactly as on H2 (same halt tuple as `core.Machine`, no CSR written) and interrupts are not taken.
- DIV/DIVU/REM/REMU (RV32M), PMP (16 entries, G = 0), a CLINT (0x0200_0000) and a PLIC (0x0C00_0000, 8 sources).

Functional, not cycle-accurate: mcycle and mtime advance by one per step (a retired instruction, a trap, or one
`wfi` stall step); the spec masks cycle and time in any comparison, and so do the tests here.
"""
from collections import namedtuple
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from bus import BusAccessError
from core import Machine

MASK = 0xFFFFFFFF
MASK64 = (1 << 64) - 1
IMEM_END = 0x4000                  # spec §2: IMEM 16 KiB at 0; the CPU fetches only from IMEM (as H2)
M, U = 3, 0
MISA = 0x40901100
MSTATUS_MIE, MSTATUS_MPIE, MSTATUS_MPP, MSTATUS_MPRV, MSTATUS_TW = 1 << 3, 1 << 7, 3 << 11, 1 << 17, 1 << 21
MIP_MSIP, MIP_MTIP, MIP_MEIP = 1 << 3, 1 << 7, 1 << 11
CLINT, PLIC = 0x02000000, 0x0C000000
CLINT_SIZE, PLIC_SIZE = 0x10000, 0x400000
UART_STATUS, UART_RX, GPIO_CHANGE = 0x20000104, 0x20000108, 0x20000208
SEQ_BASE, SEQ_COMMAND, SEQ_ACK, SEQ_FLAGS = 0x20001000, 0x20001400, 0x20001410, 0x200018C0
SEQ_BUSY, SEQ_ERROR = 2, 4  # H2 status word 0, as in fault_os_seq.h.
# mcause -> manifest halt_cause (spec §3.1); the inverse maps a core.Machine halt to its exception.
HALT_CAUSE = {2: 1, 0: 2, 1: 3, 4: 4, 6: 5, 5: 6, 7: 7, 8: 8, 11: 8, 3: 9}
CORE_CAUSE = {1: 2, 2: 0, 3: 1, 4: 4, 5: 6, 6: 5, 7: 7}

Retire = namedtuple("Retire", "pc word rd value priv")
Trap = namedtuple("Trap", "cause epc tval priv")      # priv = the mode the trap was taken from
Stall = namedtuple("Stall", "pc")                      # one `wfi` step waiting for (mip & mie) != 0


class TrapRaised(Exception):
    def __init__(self, cause, tval=0):
        super().__init__(cause)
        self.cause, self.tval = cause, tval


class Clint:
    def __init__(self):
        self.msip = self.mtimecmp = self.mtime = 0  # Reset per §6.2: MTIP starts pending.

    def read(self, offset):
        values = {0x0: self.msip, 0x4000: self.mtimecmp & MASK, 0x4004: self.mtimecmp >> 32,
                  0xBFF8: self.mtime & MASK, 0xBFFC: self.mtime >> 32}
        if offset not in values:
            raise BusAccessError(f"CLINT offset 0x{offset:x}")
        return values[offset]

    def write(self, offset, value):
        if offset == 0x0:
            self.msip = value & 1
        elif offset in (0x4000, 0x4004):
            shift = 0 if offset == 0x4000 else 32
            self.mtimecmp = ((self.mtimecmp & ~(MASK << shift)) | (value << shift)) & ((1 << 64) - 1)
        elif offset in (0xBFF8, 0xBFFC):
            shift = 0 if offset == 0xBFF8 else 32
            self.mtime = ((self.mtime & ~(MASK << shift)) | (value << shift)) & ((1 << 64) - 1)
        else:
            raise BusAccessError(f"CLINT offset 0x{offset:x}")


class Plic:
    """Standard PLIC layout, one context (hart 0 M-mode), sources 1..8, level-triggered gateways."""

    def __init__(self, source_level=None):
        self.priority, self.levels, self.claimed = [0] * 9, [False] * 9, set()
        self.enable, self.threshold = 0, 0
        self.source_level = source_level

    def pending(self):
        return {i for i in range(1, 9) if i not in self.claimed
                and (self.levels[i] or (self.source_level is not None and self.source_level(i)))}

    def best(self):
        """Highest-priority pending enabled source with priority > threshold (ties to the lowest id), or 0.

        Spec §6.2: claim != 0 exactly when MEIP = 1; priority 0 is never claimable."""
        candidates = [i for i in self.pending() if self.enable >> i & 1 and self.priority[i] > self.threshold]
        return min(candidates, key=lambda i: (-self.priority[i], i)) if candidates else 0

    def meip(self):
        return bool(self.best())

    def read(self, offset, claim=True):
        if 4 <= offset <= 32 and offset % 4 == 0:
            return self.priority[offset // 4]
        if offset == 0:
            return 0
        if offset == 0x1000:
            return sum(1 << i for i in self.pending())
        if offset == 0x2000:
            return self.enable
        if offset == 0x200000:
            return self.threshold
        if offset == 0x200004:
            source = self.best()
            if claim and source:
                self.claimed.add(source)
            return source
        raise BusAccessError(f"PLIC offset 0x{offset:x}")

    def write(self, offset, value):
        if 4 <= offset <= 32 and offset % 4 == 0:
            self.priority[offset // 4] = value & 7
        elif offset == 0:
            pass
        elif offset == 0x2000:
            self.enable = value & 0x1FE
        elif offset == 0x200000:
            self.threshold = value & 7
        elif offset == 0x200004:
            self.claimed.discard(value)
        elif offset != 0x1000:
            raise BusAccessError(f"PLIC offset 0x{offset:x}")
        else:
            raise BusAccessError("PLIC pending is read-only")


class InterruptDevices:
    """H2T-only register state. Signal inputs are supplied at functional device boundaries."""

    def __init__(self):
        self.done_pending = self.bus_err = False
        self.gpio_input = self.gpio_change = 0
        self.uart_rx = None  # None is empty, including at reset. Byte 0 is valid data.
        self.uart_overrun = False

    def receive_uart(self, byte):
        """A byte from fault_v_uart_rx (spec v0.3.2 §8): a full holding register keeps its byte and sets overrun."""
        if self.uart_rx is None:
            self.uart_rx = byte & 0xFF
        else:
            self.uart_overrun = True

    def update_sequencer(self, *, done_pending=False, bus_err=False, clear=0):
        """Apply one device event; a simultaneous set wins over a write-one-to-clear."""
        self.done_pending = done_pending or (self.done_pending and not clear & 1)
        self.bus_err = bus_err or (self.bus_err and not clear & 2)

    def complete_command(self, status):
        if not status & SEQ_ERROR:
            self.update_sequencer(done_pending=True)

    def sample_gpio(self, synchronized_input, *, clear=0):
        pins = synchronized_input & 3
        self.gpio_change = (self.gpio_change & ~clear) | (pins ^ self.gpio_input)
        self.gpio_input = pins


class SequencerBus:
    """Adapt an H2 bus with a sequencer and a side-effect-free status-word-0 callback.

    A successful command write returns on acceptance. If the device is still busy, its caller
    reports completion via machine.devices.complete_command(status) when it actually finishes.
    The engine reports rejected out-of-map accesses via machine.devices.update_sequencer(bus_err=True).
    """

    def __init__(self, inner, status):
        self.inner, self.status = inner, status

    @property
    def uart_tx_idle(self):
        return getattr(self.inner, "uart_tx_idle", None)

    def read(self, addr, size=4):
        return self.inner.read(addr, size)

    def write(self, addr, value, size=4):
        return self.inner.write(addr, value, size)

    def write_command(self, value, devices):
        self.write(SEQ_COMMAND, value, 4)
        status = self.status()
        if not status & SEQ_BUSY:
            devices.complete_command(status)


class Pmp:
    """16 entries, granularity 4 bytes (G = 0); pmpaddr holds address[33:2], with bits above 31 zero on H2T."""

    def __init__(self):
        self.cfg, self.addr = [0] * 16, [0] * 16

    def write_cfg(self, index, value):
        if self.cfg[index] & 0x80:
            return
        value &= 0x9F
        if not value & 1:
            value &= ~2                              # R = 0, W = 1 is reserved: W cleared (as Spike)
        self.cfg[index] = value

    def write_addr(self, index, value):
        locked = self.cfg[index] & 0x80 or (index < 15 and self.cfg[index + 1] & 0x98 == 0x88)
        if not locked:
            self.addr[index] = value & 0x3FFFFFFF

    def range(self, index):
        mode = self.cfg[index] >> 3 & 3
        if mode == 1:
            return (self.addr[index - 1] << 2 if index else 0), self.addr[index] << 2
        if mode == 2:
            return self.addr[index] << 2, (self.addr[index] << 2) + 4
        if mode == 3:
            ones = (~self.addr[index] & (self.addr[index] + 1)).bit_length() - 1
            size = 1 << (ones + 3)
            base = (self.addr[index] & ~((1 << ones) - 1)) << 2
            return base & ~(size - 1), (base & ~(size - 1)) + size
        return None

    def allows(self, addr, size, kind, mode):
        bit = {"r": 1, "w": 2, "x": 4}[kind]
        for index in range(16):
            span = self.range(index)
            if span is None:
                continue
            low, high = span
            touches = addr < high and addr + size > low
            if not touches:
                continue
            if not (low <= addr and addr + size <= high):
                return False                         # partial match fails in every mode
            if mode == M and not self.cfg[index] & 0x80:
                return True
            return bool(self.cfg[index] & bit)
        return mode == M


class GuardedBus:
    """Both modes map H2T devices. Trap mode prechecks PMP and legacy sequencer sizes."""

    def __init__(self, machine, inner):
        self.machine, self.inner = machine, inner

    def _route(self, addr, size, kind):
        machine = self.machine
        if not machine.halting() and not machine.pmp.allows(addr, size, kind, machine.data_mode()):
            raise BusAccessError(f"PMP denies {kind} at 0x{addr:08x}")
        device, offset = self.interrupt_controller(addr)
        if device is not None:
            if size != 4 or addr & 3:
                raise BusAccessError("CLINT/PLIC accept aligned word accesses only")
            return device, offset
        if SEQ_BASE <= addr < SEQ_BASE + 0x1000:
            offset = addr - SEQ_BASE
            if kind == "w" and (offset & ~3) in (0x408, 0x40C):
                raise BusAccessError("SEQ_CERT absent on k4_62")
            if kind == "w" and offset < 0x400 and isinstance(self.inner, SequencerBus):
                if self.inner.status() & SEQ_BUSY:
                    raise BusAccessError("busy sequencer configuration")
            if not machine.halting():
                permitted = 0x800 <= offset <= 0xBFC if kind == "r" else offset <= 0x410
                if size != 4 or offset & 3 or not permitted:
                    raise BusAccessError(f"unsupported sequencer {kind} at 0x{addr:08x}")
        if (addr & ~3) in (SEQ_FLAGS, SEQ_ACK, GPIO_CHANGE, UART_RX):
            if size != 4 or addr & 3 or (addr == SEQ_FLAGS and kind != "r") or (addr == SEQ_ACK and kind != "w"):
                raise BusAccessError("invalid H2T device access")
            return self, addr
        if self.inner is None:
            raise BusAccessError(f"no bus at 0x{addr:08x}")
        return None, None

    def interrupt_controller(self, addr):
        machine = self.machine
        for base, span, device in ((CLINT, CLINT_SIZE, machine.clint), (PLIC, PLIC_SIZE, machine.plic)):
            if base <= addr < base + span:
                return device, addr - base
        return None, None

    def read(self, addr, size=4):
        device, offset = self._route(addr, size, "r")
        devices = self.machine.devices
        if device is self:
            if addr == SEQ_FLAGS:
                return int(devices.done_pending) | (int(devices.bus_err) << 1)
            if addr == GPIO_CHANGE:
                return devices.gpio_change
            return devices.uart_rx if devices.uart_rx is not None else 0
        if device is not None:
            return device.read(offset)
        value = self.inner.read(addr, size)
        if addr == UART_STATUS:
            return (value & ~12) | (4 if devices.uart_rx is not None else 0) | (8 if devices.uart_overrun else 0)
        return value

    def write(self, addr, value, size=4):
        device, offset = self._route(addr, size, "w")
        devices = self.machine.devices
        if device is self:
            if addr == SEQ_ACK:
                devices.update_sequencer(clear=value)
            elif addr == GPIO_CHANGE:
                devices.sample_gpio(devices.gpio_input, clear=value)
            else:
                devices.uart_rx, devices.uart_overrun = None, False
        elif device is not None:
            return device.write(offset, value)
        elif addr == SEQ_COMMAND and size == 4 and isinstance(self.inner, SequencerBus):
            self.inner.write_command(value, devices)
        else:
            return self.inner.write(addr, value, size)


def divide(op, left, right):
    """RV32M DIV, DIVU, REM, REMU (f3 4..7), with the specified results for division by zero and overflow."""
    signed_left = left - (1 << 32) if left >> 31 else left
    signed_right = right - (1 << 32) if right >> 31 else right
    if op == 4:
        if right == 0:
            return MASK
        if signed_left == -(1 << 31) and signed_right == -1:
            return left
        quotient = abs(signed_left) // abs(signed_right)
        return (-quotient if (signed_left < 0) != (signed_right < 0) else quotient) & MASK
    if op == 5:
        return MASK if right == 0 else left // right
    if op == 6:
        if right == 0:
            return left
        if signed_left == -(1 << 31) and signed_right == -1:
            return 0
        remainder = abs(signed_left) % abs(signed_right)
        return (-remainder if signed_left < 0 else remainder) & MASK
    return left if right == 0 else left % right


class H2TMachine(Machine):
    def __init__(self, words, bus=None, base=0, halt_on_trap=True, enforce_map=True, *, source_level=None):
        super().__init__(words, None, base, {"zmmul"})
        self.mode = M
        self.clint, self.plic, self.pmp = Clint(), Plic(self.device_source_level), Pmp()
        self.devices = InterruptDevices()
        self.source_level = source_level
        self.bus = GuardedBus(self, bus)
        self.csr = {"mstatus": 0x1800, "mie": 0, "mtvec": 0, "mcounteren": 0, "mscratch": 0, "mepc": 0,
                    "mcause": 0, "mtval": 0, "mfvhalt": 1 if halt_on_trap else 0}
        self.mcycle, self.minstret = 0, 0
        self._last_trap = None
        # enforce_map=False only for the Spike differential, whose image sits at 0x8000_0000.
        self.enforce_map, self.waiting = enforce_map, False

    # ----- state helpers
    def device_source_level(self, source):
        """Read a device level, falling back to the optional hook where state is unavailable."""
        devices, bus = self.devices, self.bus.inner
        if source == 1:
            return devices.done_pending
        if source == 2 and isinstance(bus, SequencerBus):
            return bool(bus.status() & SEQ_ERROR)
        if source == 5:
            idle = getattr(bus, "uart_tx_idle", None)
            if idle is not None:
                return idle
        if source == 6:
            return devices.uart_rx is not None
        if source == 7:
            return bool(devices.gpio_change)
        if source == 8:
            return devices.bus_err
        return self.source_level is not None and self.source_level(source)

    def data_mode(self):
        status = self.csr["mstatus"]
        if self.mode == M and status & MSTATUS_MPRV:
            return (status & MSTATUS_MPP) >> 11
        return self.mode

    def mip(self):
        clint = self.clint
        return ((MIP_MSIP if clint.msip & 1 else 0) | (MIP_MTIP if clint.mtime >= clint.mtimecmp else 0)
                | (MIP_MEIP if self.plic.meip() else 0))

    def halting(self):
        return bool(self.csr["mfvhalt"] & 1)

    @property
    def trap_seen(self):
        return self._last_trap is not None

    @property
    def trap_cause(self):
        return self._last_trap.cause if self.trap_seen else 0

    @property
    def halt_cause(self):
        if self.halt is not None:
            return self.halt[0]
        return HALT_CAUSE.get(self.trap_cause, 0) if self.trap_seen else 0

    @property
    def fault_pc(self):
        if self.halt is not None:
            return self.halt[1]
        return self._last_trap.epc if self.trap_seen else 0

    @property
    def fault_addr(self):
        if self.halt is not None:
            return self.halt[2]
        return self._last_trap.tval if self.trap_seen else 0

    # ----- CSRs (spec §3)
    def csr_read(self, address):
        status = self.csr["mstatus"]
        counters = {0xB00: self.mcycle, 0xB02: self.minstret, 0xC00: self.mcycle, 0xC01: self.clint.mtime,
                    0xC02: self.minstret}
        fixed = {0xF11: 0, 0xF12: 0, 0xF13: 0x00020001, 0xF14: 0, 0xF15: 0, 0x301: MISA,
                 0x30A: 0, 0x310: 0, 0x31A: 0, 0x320: 0}
        named = {0x300: "mstatus", 0x304: "mie", 0x305: "mtvec", 0x306: "mcounteren", 0x340: "mscratch",
                 0x341: "mepc", 0x342: "mcause", 0x343: "mtval", 0x7C0: "mfvhalt"}
        if address in named:
            return self.csr[named[address]]
        if address in fixed:
            return fixed[address]
        if address == 0x344:
            return self.mip()
        if 0x3A0 <= address <= 0x3A3:
            index = (address - 0x3A0) * 4
            return sum(self.pmp.cfg[index + i] << (8 * i) for i in range(4))
        if 0x3B0 <= address <= 0x3BF:
            return self.pmp.addr[address - 0x3B0]
        for low, value in counters.items():
            if address == low:
                return value & MASK
            if address == low + 0x80:
                return value >> 32 & MASK
        if 0xB03 <= address <= 0xB1F or 0xB83 <= address <= 0xB9F or 0x323 <= address <= 0x33F:
            return 0
        if 0xC03 <= address <= 0xC1F or 0xC83 <= address <= 0xC9F:
            return 0
        raise TrapRaised(2)

    def csr_accessible(self, address):
        if (address >> 8 & 3) > self.mode:
            return False
        low = address & ~0x80
        if self.mode == U and 0xC00 <= low <= 0xC1F:
            index = low - 0xC00
            return index < 3 and bool(self.csr["mcounteren"] >> index & 1)
        return True

    def csr_write(self, address, value):
        value &= MASK
        if address == 0x300:
            old = self.csr["mstatus"]
            mpp = value & MSTATUS_MPP
            if mpp not in (0, MSTATUS_MPP):
                mpp = old & MSTATUS_MPP
            self.csr["mstatus"] = (value & (MSTATUS_MIE | MSTATUS_MPIE | MSTATUS_MPRV | MSTATUS_TW)) | mpp
        elif address == 0x304:
            self.csr["mie"] = value & (MIP_MSIP | MIP_MTIP | MIP_MEIP)
        elif address == 0x305:
            self.csr["mtvec"] = value & ~3
        elif address == 0x306:
            self.csr["mcounteren"] = value & 7
        elif address == 0x340:
            self.csr["mscratch"] = value
        elif address == 0x341:
            self.csr["mepc"] = value & ~3
        elif address == 0x342:
            self.csr["mcause"] = value & 0x8000000F
        elif address == 0x343:
            self.csr["mtval"] = value
        elif address == 0x7C0:
            self.csr["mfvhalt"] = value & 1
        elif 0x3A0 <= address <= 0x3A3:
            for i in range(4):
                self.pmp.write_cfg((address - 0x3A0) * 4 + i, value >> (8 * i) & 0xFF)
        elif 0x3B0 <= address <= 0x3BF:
            self.pmp.write_addr(address - 0x3B0, value)
        elif address in (0xB00, 0xB80):
            shift = 0 if address == 0xB00 else 32
            self.mcycle = ((self.mcycle & ~(MASK << shift)) | (value << shift)) & MASK64
        elif address in (0xB02, 0xB82):
            shift = 0 if address == 0xB02 else 32
            self.minstret = ((self.minstret & ~(MASK << shift)) | (value << shift)) & MASK64
        # misa, mip, menvcfg(h), mstatush, mcountinhibit, mhpm*: writes ignored (WARL / read-only zero)

    def execute_csr(self, word, pc):
        f3, rd, rs1, address = word >> 12 & 7, word >> 7 & 31, word >> 15 & 31, word >> 20
        source = rs1 if f3 >= 5 else self.registers[rs1]
        writes = f3 in (1, 5) or rs1 != 0
        if not self.csr_accessible(address) or (writes and address >> 10 == 3):
            raise TrapRaised(2, word)
        try:
            old = self.csr_read(address)
        except TrapRaised:
            raise TrapRaised(2, word) from None
        if writes:
            new = {1: source, 2: old | source, 3: old & ~source}[f3 if f3 < 4 else f3 - 4]
            self.csr_write(address, new)
        return old

    # ----- traps
    def take_trap(self, cause, epc, tval, interrupt=False):
        record = Trap((cause | 0x80000000) if interrupt else cause, epc, tval & MASK, self.mode)
        status = self.csr["mstatus"]
        mie = status & MSTATUS_MIE
        status = (status & ~(MSTATUS_MPIE | MSTATUS_MIE | MSTATUS_MPP)) | (MSTATUS_MPIE if mie else 0)
        self.csr.update(mstatus=status | (self.mode << 11), mepc=epc & ~3, mcause=record.cause, mtval=tval & MASK)
        self._last_trap = record
        self.mode = M
        self.pc = self.csr["mtvec"]
        return record

    def exception(self, cause, pc, tval):
        if self.halting():
            # As H2 (spec §3.1): the halt tuple of core.Machine, no CSR written, no retire.
            addr = 0 if cause in (2, 3, 8, 11) else tval
            self.halt = (HALT_CAUSE[cause], pc, addr)
            return None
        return self.take_trap(cause, pc, tval)

    def pending_interrupt(self):
        if self.halting():
            return None
        ready = self.mip() & self.csr["mie"]
        if not ready or (self.mode == M and not self.csr["mstatus"] & MSTATUS_MIE):
            return None
        for bit, cause in ((MIP_MEIP, 11), (MIP_MSIP, 3), (MIP_MTIP, 7)):
            if ready & bit:
                return cause

    def stop(self, cause, addr=0):
        # core.Machine checks alignment before dispatch, but §2 treats controller misalignment as an access fault.
        if cause in (4, 5) and not self.halting() and self.bus.interrupt_controller(addr)[0] is not None:
            cause += 2
        super().stop(cause, addr)
        return None

    # ----- one step
    def step(self):
        if self.halt is not None:
            return None
        self.mcycle = (self.mcycle + 1) & MASK64
        self.clint.mtime = (self.clint.mtime + 1) & MASK64
        if self.waiting:
            # A stalled wfi retires first when a locally enabled interrupt becomes pending (spec §5); the interrupt,
            # if eligible, is taken on the next step with mepc = the instruction after the wfi.
            if not self.mip() & self.csr["mie"]:
                return Stall(self.pc)
            self.waiting = False
            return self.retire(self.pc, 0x10500073, 0, 0)
        cause = self.pending_interrupt()
        if cause is not None:
            return self.take_trap(cause, self.pc, 0, interrupt=True)
        pc = self.pc
        offset = pc - self.base
        if self.enforce_map and not (0 <= pc < IMEM_END):
            return self.exception(1, pc, pc)
        if (not self.halting() and 0 <= offset < len(self.words) * 4 and not pc & 3
                and not self.pmp.allows(pc, 4, "x", self.mode)):
            return self.exception(1, pc, pc)
        word = self.words[offset // 4] if 0 <= offset < len(self.words) * 4 and not pc & 3 else None
        try:
            special = self.system(word, pc) if word is not None else None
        except TrapRaised as trap:
            return self.exception(trap.cause, pc, trap.tval)
        if special is not None:
            return special
        commit = super().step()
        if self.halt is not None:
            h2_cause, halt_pc, addr = self.halt
            self.halt = None
            cause = {8: 11 if self.mode == M else 8, 9: 3}.get(h2_cause, CORE_CAUSE.get(h2_cause))
            tval = {2: word, 3: halt_pc, 8: 0, 11: 0}.get(cause, addr)
            return self.exception(cause, halt_pc, tval if tval is not None else 0)
        self.minstret = (self.minstret + 1) & MASK64
        return Retire(*commit[:4], self.mode)

    def retire(self, pc, word, rd, value, next_pc=None):
        value &= MASK
        if rd:
            self.registers[rd] = value
        self.pc = (pc + 4) & MASK if next_pc is None else next_pc
        self.minstret = (self.minstret + 1) & MASK64
        return Retire(pc, word, rd, value if rd else 0, self.mode)

    def system(self, word, pc):
        """Instructions H2 halts on but H2T executes. Returns a step record, or None to let core.Machine run it."""
        opcode, f3, f7 = word & 127, word >> 12 & 7, word >> 25
        rd = word >> 7 & 31
        if word == 0x30200073:                                        # mret
            if self.mode != M:
                raise TrapRaised(2, word)
            status = self.csr["mstatus"]
            previous = (status & MSTATUS_MPP) >> 11
            status = (status & ~(MSTATUS_MIE | MSTATUS_MPP)) | MSTATUS_MPIE | (MSTATUS_MIE if status & MSTATUS_MPIE else 0)
            if previous != M:
                status &= ~MSTATUS_MPRV
            self.csr["mstatus"] = status
            record = self.retire(pc, word, 0, 0, self.csr["mepc"])
            self.mode = previous
            return record
        if word == 0x10500073:                                        # wfi
            if self.mode == U and self.csr["mstatus"] & MSTATUS_TW:
                raise TrapRaised(2, word)
            if not self.mip() & self.csr["mie"]:
                self.waiting = True
                return Stall(pc)
            return self.retire(pc, word, 0, 0)
        if word in (0x00000073, 0x00100073):                          # ecall, ebreak
            raise TrapRaised(3 if word == 0x00100073 else (11 if self.mode == M else 8),
                             pc if word == 0x00100073 else 0)
        if opcode == 0x73:
            if f3 in (1, 2, 3, 5, 6, 7):
                old = self.execute_csr(word, pc)
                # A write to minstret is what the next instruction sees: this one does not add to it.
                address = word >> 20
                writes = f3 in (1, 5) or word >> 15 & 31
                record = self.retire(pc, word, rd, old)
                if writes and address in (0xB02, 0xB82):
                    self.minstret = (self.minstret - 1) & MASK64
                if writes and address in (0xB00, 0xB80):
                    # mcycle ticks at the start of each step: undo the next tick so the next instruction reads
                    # the written value, as for minstret.
                    self.mcycle = (self.mcycle - 1) & MASK64
                return record
            raise TrapRaised(2, word)
        if opcode == 0x33 and f7 == 1 and f3 >= 4:                    # DIV, DIVU, REM, REMU
            left, right = self.registers[word >> 15 & 31], self.registers[word >> 20 & 31]
            return self.retire(pc, word, rd, divide(f3, left, right))
        return None


def run(words, bus=None, *, base=0, max_steps=4096, halt_on_trap=True, source_level=None):
    machine = H2TMachine(words, bus, base, halt_on_trap, source_level=source_level)
    records = []
    for _ in range(max_steps):
        record = machine.step()
        if machine.halt is not None:
            return records, machine.halt
        records.append(record)
    raise ValueError("CPU exceeded instruction budget")
