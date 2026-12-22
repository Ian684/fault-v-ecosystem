"""The rules of the H2T model one by one: device registers, PMP, CSRs, traps and division (h2t_arch.md, RISC-V privileged spec).

Spike confirms the instructions with random programs (fuzz_simulator.py). It has none of the H2T devices and none of the
halt mode, so those rules are only checked here."""
import random
import unittest

from test_h2t_sim import (EBREAK, ECALL, MCAUSE, MCOUNTEREN, MIE, MRET, MSCRATCH, MSTATUS, MTVAL, WFI, BusAccessError, Ram, csr, csrr,
                          csrw, h2t, imm, load_value, nop, reg)

M, U, ALL = h2t.M, h2t.U, 0xFFFFFFFF
CONFIG, COMMAND = h2t.SEQ_BASE, h2t.SEQ_COMMAND


class Inner:
    """The bus behind the model: remembers every access."""

    def __init__(self):
        self.seen = []

    def read(self, addr, size):
        self.seen.append(("r", addr, size))
        return 0x55

    def write(self, addr, value, size):
        self.seen.append(("w", addr, size))


class DeviceTests(unittest.TestCase):
    def refuse(self, action, message=""):
        with self.assertRaisesRegex(BusAccessError, message):
            action()

    def test_clint(self):
        clint = h2t.Clint()
        for offset, value in ((0, ALL), (0x4000, 5), (0x4004, 6), (0xBFF8, 7), (0xBFFC, 8)):
            clint.write(offset, value)
        self.assertEqual([clint.read(offset) for offset in (0, 0x4000, 0x4004, 0xBFF8, 0xBFFC)], [1, 5, 6, 7, 8])
        self.assertEqual((clint.mtimecmp, clint.mtime), (6 << 32 | 5, 8 << 32 | 7))
        for offset in (4, 0x4008, 0xBFF4):
            self.refuse(lambda: clint.read(offset), "CLINT offset")
            self.refuse(lambda: clint.write(offset, 0), "CLINT offset")

    def test_plic_registers(self):
        plic = h2t.Plic()
        for source in range(1, 9):
            plic.write(4 * source, source + 8)                      # three bits of priority
        for offset, value in ((0, ALL), (0x2000, ALL), (0x200000, ALL)):
            plic.write(offset, value)
        self.assertEqual([plic.read(offset) for offset in (0, *range(4, 36, 4), 0x2000, 0x200000)],
                         [0, 1, 2, 3, 4, 5, 6, 7, 0, 0x1FE, 7])
        self.refuse(lambda: plic.write(0x1000, 0), "read-only")
        for offset in (6, 36, 0x1004, 0x2004, 0x200008):
            self.refuse(lambda: plic.read(offset), "PLIC offset")
            self.refuse(lambda: plic.write(offset, 0), "PLIC offset")

    def test_plic_needs_the_enable_bit(self):
        plic = h2t.Plic()
        plic.levels[3], plic.priority[3] = True, 1
        self.assertEqual((plic.meip(), plic.read(0x200004), plic.read(0x1000)), (False, 0, 8))
        plic.write(0x2000, 8)
        self.assertEqual((plic.meip(), plic.read(0x200004), plic.read(0x1000)), (True, 3, 0))

    def test_flags_change_only_with_their_event(self):
        devices = h2t.InterruptDevices()
        devices.update_sequencer(bus_err=True)
        self.assertEqual((devices.done_pending, devices.bus_err), (False, True))
        devices.update_sequencer(done_pending=True, clear=2)
        self.assertEqual((devices.done_pending, devices.bus_err), (True, False))


class RoutingTests(unittest.TestCase):
    def machine(self, halting, status=0, plain=False):
        self.inner = Inner()
        return h2t.H2TMachine([nop()], self.inner if plain else h2t.SequencerBus(self.inner, lambda: status), halt_on_trap=halting)

    def test_controllers_take_aligned_words_only(self):
        for address, size in ((h2t.CLINT, 2), (h2t.CLINT + 2, 4), (h2t.PLIC, 1)):
            for access in (lambda bus: bus.read(address, size), lambda bus: bus.write(address, 0, size)):
                with self.subTest(address=address, size=size), self.assertRaisesRegex(BusAccessError, "aligned word accesses only"):
                    access(self.machine(False).bus)

    def test_sequencer_window(self):
        # (halt mode, kind, address, size, status, a plain bus behind it) -> what the inner bus sees, or the refusal
        busy, passed = h2t.SEQ_BUSY, None
        for halting, kind, address, size, status, plain, refusal in (
                (True, "r", CONFIG + 0x408, 4, 0, False, passed), (True, "w", CONFIG + 0x408, 4, 0, False, "SEQ_CERT absent"),
                (True, "w", CONFIG + 0x40E, 2, 0, False, "SEQ_CERT absent"), (True, "r", CONFIG, 4, busy, False, passed),
                (True, "w", CONFIG, 4, busy, False, "busy sequencer"), (True, "w", CONFIG, 4, 0, False, passed),
                (True, "w", CONFIG, 4, busy, True, passed), (True, "w", CONFIG + 0x3FC, 4, busy, False, "busy sequencer"),
                (True, "w", COMMAND, 4, busy, False, passed), (True, "w", COMMAND, 2, 0, False, passed), (True, "w", COMMAND, 4, 0, True, passed),
                (True, "w", h2t.SEQ_FLAGS, 4, 0, False, "invalid H2T device"), (True, "r", h2t.SEQ_ACK, 4, 0, False, "invalid H2T device"),
                (True, "r", h2t.SEQ_FLAGS + 2, 4, 0, False, "invalid H2T device"), (True, "r", h2t.SEQ_FLAGS, 2, 0, False, "invalid H2T device"),
                (False, "r", CONFIG + 0x800, 4, 0, False, passed), (False, "r", CONFIG + 0xBFC, 4, 0, False, passed),
                (False, "r", CONFIG + 0x7FC, 4, 0, False, "unsupported sequencer r"), (False, "r", CONFIG + 0xC00, 4, 0, False, "unsupported sequencer r"),
                (False, "r", CONFIG + 0x802, 4, 0, False, "unsupported sequencer r"), (False, "r", CONFIG + 0x800, 2, 0, False, "unsupported sequencer r"),
                (False, "w", CONFIG + 0x414, 4, 0, False, "unsupported sequencer w"), (False, "w", CONFIG, 4, 0, False, passed)):
            with self.subTest(halting=halting, kind=kind, address=hex(address), size=size, status=status, plain=plain):
                bus = self.machine(halting, status, plain).bus

                def access():
                    return bus.read(address, size) if kind == "r" else bus.write(address, 1, size)
                if refusal is passed:
                    access()
                    self.assertEqual(self.inner.seen, [(kind, address, size)])
                else:
                    with self.assertRaisesRegex(BusAccessError, refusal):
                        access()
                    self.assertEqual(self.inner.seen, [])

    def test_no_bus(self):
        machine = h2t.H2TMachine([nop()], None)
        with self.assertRaisesRegex(BusAccessError, "no bus at 0x10000000"):
            machine.bus.read(0x10000000, 4)
        self.assertEqual(machine.bus.read(h2t.GPIO_CHANGE, 4), 0)             # the devices of the core are still there

    def test_pmp_binds_only_in_trap_mode(self):
        for halting in (True, False):
            machine = self.machine(halting)
            machine.pmp.addr[0], machine.pmp.cfg[0] = 0x3FFFFFFF, 0x98      # locked, everything, no permission
            if halting:
                self.assertEqual(machine.bus.read(0x10000000, 4), 0x55)
                self.assertIsInstance(machine.step(), h2t.Retire)
            else:
                with self.assertRaisesRegex(BusAccessError, "PMP denies r"):
                    machine.bus.read(0x10000000, 4)
                self.assertEqual(machine.step(), h2t.Trap(1, 0, 0, M))      # no fetch either


class PmpTests(unittest.TestCase):
    def test_locks(self):
        pmp = h2t.Pmp()
        pmp.write_cfg(0, 0x1B)
        self.assertEqual(pmp.cfg[0], 0x1B)                                  # W stays when R is set
        pmp.write_cfg(0, 0x7F)
        self.assertEqual(pmp.cfg[0], 0x1F)                                  # bits 5 and 6 do not exist
        for index, value in ((0, 5), (15, 7)):
            pmp.write_addr(index, value)
        for config, writable in ((0x18, True), (0x88, False), (0x90, True), (0x08, True)):     # only a locked TOR entry needs entry 1
            pmp.cfg[2] = config
            pmp.addr[1] = 1
            pmp.write_addr(1, 2)
            self.assertEqual(pmp.addr[1], 2 if writable else 1, hex(config))
        pmp.write_cfg(3, 0x80)
        pmp.write_addr(3, 9)
        pmp.write_cfg(3, 0x1F)
        self.assertEqual((pmp.addr[3], pmp.cfg[3]), (0, 0x80))
        pmp.write_addr(15, ALL)
        self.assertEqual(pmp.addr[15], 0x3FFFFFFF)

    def test_ranges(self):
        pmp = h2t.Pmp()
        pmp.addr[0], pmp.addr[1], pmp.addr[15] = 0x100, 0x200 | 0b11, 0x3FFFFFFF
        for config, first, second in ((0x00, None, None), (0x08, (0, 0x400), (0x400, 0x80C)), (0x10, (0x400, 0x404), (0x80C, 0x810)),
                                      (0x18, (0x400, 0x408), (0x800, 0x820))):
            pmp.cfg[0] = pmp.cfg[1] = config
            self.assertEqual((pmp.range(0), pmp.range(1)), (first, second), hex(config))

    def test_the_first_entry_that_touches_decides(self):
        pmp = h2t.Pmp()
        pmp.addr[1], pmp.cfg[1] = 0x100, 0x11                               # one word at 0x400: read only
        pmp.addr[15], pmp.cfg[15] = 0x3FFFFFFF, 0x1F                        # the rest: everything
        for address, kind, user in ((0, "w", True), (0x3FC, "w", True), (0x400, "r", True), (0x400, "w", False), (0x400, "x", False),
                                    (0x404, "w", True), (0x402, "r", False), (0x3FE, "r", False)):
            self.assertEqual(pmp.allows(address, 4, kind, U), user, (hex(address), kind))
            self.assertEqual(pmp.allows(address, 4, kind, M), not address & 3, (hex(address), kind))
        pmp.cfg[15] = 0
        self.assertEqual((pmp.allows(0, 4, "r", U), pmp.allows(0, 4, "r", M)), (False, True))


class DivideTests(unittest.TestCase):
    def test_quotient_and_remainder(self):
        edge, rng = (0, 1, 2, 7, 0x7FFFFFFF, 0x80000000, 0x80000001, 0xFFFFFFF9, ALL), random.Random(1)
        pairs = [(a, b) for a in edge for b in edge] + [(rng.getrandbits(32), rng.getrandbits(rng.randint(1, 32))) for _ in range(2000)]
        for left, right in pairs:
            for quotient_op, signed in ((4, True), (5, False)):
                quotient, remainder = (h2t.divide(op, left, right) for op in (quotient_op, quotient_op + 2))
                a, b, q, r = ((x - (1 << 32) if signed and x >> 31 else x) for x in (left, right, quotient, remainder))
                if b == 0:
                    self.assertEqual((quotient, remainder), (ALL, left))
                elif signed and (a, b) == (-(1 << 31), -1):
                    self.assertEqual((quotient, remainder), (left, 0))
                else:                                                       # truncation towards zero: this pair is the only one
                    self.assertEqual(q * b + r, a)
                    self.assertTrue(abs(r) < abs(b) and (r == 0 or (r < 0) == (a < 0)), (left, right, signed))


class CsrTests(unittest.TestCase):
    def machine(self, *program, **options):
        return h2t.H2TMachine([*program, EBREAK], Ram([(0x10000000, 0x10000010)]), **{"halt_on_trap": False, **options})

    def test_registers(self):
        machine = self.machine()
        for address, value, kept in ((MIE, ALL, 0x888), (MCOUNTEREN, ALL, 7), (MSCRATCH, ALL, ALL), (MCAUSE, ALL, 0x8000000F), (MTVAL, ALL, ALL),
                                     (0xB00, 5, 5), (0xB80, 6, 6), (0xB02, 7, 7), (0xB82, 8, 8), (0x3A1, 0x1B00009F, 0x1B00009F), (0x3B9, ALL, 0x3FFFFFFF)):
            machine.csr_write(address, value)
            self.assertEqual(machine.csr_read(address), kept, hex(address))
        machine.clint.mtime = 9 << 32 | 10
        self.assertEqual((machine.mcycle, machine.minstret), (6 << 32 | 5, 8 << 32 | 7))
        self.assertEqual([machine.csr_read(address) for address in (0xC00, 0xC80, 0xC01, 0xC81, 0xC02, 0xC82)], [5, 6, 10, 9, 7, 8])
        self.assertEqual((machine.pmp.cfg[4], machine.pmp.cfg[7]), (0x9F, 0x1B))

    def test_registers_without_a_function_ignore_writes(self):
        machine = self.machine()
        before = (dict(machine.csr), machine.mcycle, machine.minstret, machine.clint.mtime)
        for address in (0x301, 0x30A, 0x310, 0x31A, 0x320, 0x323, 0x344, 0xB03, 0xB83):
            machine.csr_write(address, 0x5A5A5A5A)
        self.assertEqual((machine.csr, machine.mcycle, machine.minstret, machine.clint.mtime), before)

    def test_which_addresses_exist(self):
        machine, zero = self.machine(), []
        for low, high in ((0xB03, 0xB1F), (0xB83, 0xB9F), (0x323, 0x33F), (0xC03, 0xC1F), (0xC83, 0xC9F)):
            zero += range(low, high + 1)
        known = {0xB00, 0xB02, 0xB80, 0xB82, 0xC00, 0xC01, 0xC02, 0xC80, 0xC81, 0xC82, 0xF11, 0xF12, 0xF13, 0xF14, 0xF15, 0x300, 0x301, 0x304,
                 0x305, 0x306, 0x30A, 0x310, 0x31A, 0x320, 0x340, 0x341, 0x342, 0x343, 0x344, 0x7C0, *range(0x3A0, 0x3A4), *range(0x3B0, 0x3C0)}
        for address in range(4096):
            try:
                value = machine.csr_read(address)
            except h2t.TrapRaised as trap:
                self.assertEqual(trap.cause, 2)
                value = None
            self.assertEqual(value is not None, address in known or address in zero, hex(address))
            self.assertTrue(address not in zero or value == 0, hex(address))

    def test_user_mode_sees_the_counters_it_was_given(self):
        machine = self.machine()
        for given in range(8):
            machine.csr["mcounteren"] = given
            for mode in (M, U):
                machine.mode = mode
                got = [machine.csr_accessible(base + index) for base in (0xC00, 0xC80) for index in (0, 1, 2, 3, 31)]
                self.assertEqual(got, [mode == M or bool(given >> index & 1) for index in (0, 1, 2, 3, 31)] * 2)
        self.assertEqual([machine.csr_accessible(address) for address in (0x001, 0x300, 0xF14)], [True, False, False])

    def test_instructions(self):
        # x1 = 0b1100; mscratch starts as 0b1010
        for f3, operand, new in ((1, 1, 0b1100), (2, 1, 0b1110), (3, 1, 0b0010), (5, 5, 5), (6, 5, 0b1111), (7, 2, 0b1000),
                                 (1, 0, 0), (2, 0, 0b1010), (3, 0, 0b1010), (5, 0, 0), (6, 0, 0b1010), (7, 0, 0b1010)):
            machine = self.machine(csr(f3, 7, operand, MSCRATCH))
            machine.registers[1], machine.csr["mscratch"] = 0b1100, 0b1010
            self.assertEqual(machine.step(), h2t.Retire(0, csr(f3, 7, operand, MSCRATCH), 7, 0b1010, M))
            self.assertEqual((machine.registers[7], machine.csr["mscratch"]), (0b1010, new), (f3, operand))
            # A read-only register takes no write, not even one of the same value.
            machine = self.machine(csr(f3, 7, operand, 0xF14))
            self.assertEqual(isinstance(machine.step(), h2t.Retire), f3 not in (1, 5) and operand == 0, (f3, operand))
        self.assertEqual(self.machine(csrr(0, 0xF13)).step(), h2t.Retire(0, csrr(0, 0xF13), 0, 0, M))
        for word in (csr(4, 1, 0, MSCRATCH), 0x10200073, 0x7B200073, 0x00200073):      # funct3 4, sret, dret, uret
            self.assertEqual(self.machine(word).step(), h2t.Trap(2, 0, word, M))

    def test_every_way_to_write_a_counter(self):
        for low, before in ((0xB00, 0x3F), (0xB02, 0x40)):                  # both read 0x40 in the first instruction; x5 = 9
            for f3, operand, after in ((1, 5, 9), (2, 5, 0x49), (3, 5, 0x40), (5, 9, 9), (6, 9, 0x49), (7, 9, 0x40), (1, 0, 0), (5, 0, 0),
                                       (2, 0, 0x41), (3, 0, 0x41), (6, 0, 0x41), (7, 0, 0x41)):         # no write: it counts on
                machine = self.machine(csr(f3, 0, operand, low), csrr(6, low))
                machine.registers[5] = 9
                machine.mcycle = machine.minstret = before
                machine.step(), machine.step()
                self.assertEqual(machine.registers[6], after, (hex(low), f3, operand))

    def test_counters_seen_by_the_next_instruction(self):
        for low in (0xB00, 0xB02):
            machine = self.machine(csrr(1, low), csrr(2, low), csrw(MSCRATCH, 0), csrr(3, low), csrr(4, low + 0x80), csrw(low + 0x80, 5), csrr(6, low),
                                   csrr(7, low + 0x80))
            machine.registers[5] = 9
            for _ in range(8):
                self.assertIsInstance(machine.step(), h2t.Retire)
            one, two, three, four, six, seven = (machine.registers[index] for index in (1, 2, 3, 4, 6, 7))
            self.assertEqual((two - one, three - two, four, six - three, seven), (1, 2, 0, 2, 9), hex(low))


class TrapTests(unittest.TestCase):
    machine = CsrTests.machine

    def test_trap_and_return_stack_the_interrupt_enable(self):
        for enabled in (0, h2t.MSTATUS_MIE):
            for mode in (M, U):
                machine = self.machine(ECALL)
                machine.csr["mstatus"], machine.mode = enabled, mode
                machine.pmp.addr[0], machine.pmp.cfg[0] = 0x3FFFFFFF, 0x1F
                self.assertEqual(machine.step(), h2t.Trap(11 if mode == M else 8, 0, 0, mode))
                self.assertEqual((machine.mode, machine.csr["mstatus"]), (M, mode << 11 | (h2t.MSTATUS_MPIE if enabled else 0)))
        for previous, kept in ((M, h2t.MSTATUS_MPRV), (U, 0)):
            for before, after in ((0, 0), (h2t.MSTATUS_MPIE, h2t.MSTATUS_MIE)):
                machine = self.machine(MRET)
                machine.csr["mstatus"] = previous << 11 | before | h2t.MSTATUS_MPRV
                self.assertIsInstance(machine.step(), h2t.Retire)
                self.assertEqual((machine.mode, machine.csr["mstatus"]), (previous, h2t.MSTATUS_MPIE | after | kept))

    def test_data_accesses_with_the_previous_privilege(self):
        machine = self.machine()
        for mode in (M, U):
            for previous in (M, U):
                for flag in (0, h2t.MSTATUS_MPRV):
                    machine.mode, machine.csr["mstatus"] = mode, previous << 11 | flag
                    self.assertEqual(machine.data_mode(), previous if flag and mode == M else mode)

    def test_user_code_needs_execute_permission(self):
        for config, trapped in ((0x1B, True), (0x1C, False)):
            machine = self.machine(nop())
            machine.mode, machine.pmp.addr[0], machine.pmp.cfg[0] = U, 0x3FFFFFFF, config
            self.assertEqual(machine.step(), h2t.Trap(1, 0, 0, U) if trapped else h2t.Retire(0, nop(), 0, 0, U))
        machine = self.machine()
        machine.pc = 8                                                      # inside IMEM, behind the image
        self.assertEqual(machine.step(), h2t.Trap(1, 8, 8, M))

    def test_machine_mode_takes_interrupts_only_when_enabled(self):
        for enabled, taken in ((0, False), (h2t.MSTATUS_MIE, True)):
            machine = self.machine(nop())
            machine.csr.update(mie=h2t.MIP_MTIP, mstatus=enabled)
            self.assertEqual(isinstance(machine.step(), h2t.Trap), taken)
            machine = self.machine(nop())                                   # nothing is enabled in mie
            machine.csr.update(mstatus=enabled)
            self.assertIsInstance(machine.step(), h2t.Retire)

    def test_wfi(self):
        def stall(mode, wait, pending=False):
            machine = self.machine(WFI)
            machine.pmp.addr[0], machine.pmp.cfg[0] = 0x3FFFFFFF, 0x1F
            machine.mode, machine.csr["mstatus"], machine.csr["mie"] = mode, wait, h2t.MIP_MTIP if pending else 0
            return type(machine.step())
        self.assertEqual([stall(mode, wait) for mode, wait in ((M, 0), (M, h2t.MSTATUS_TW), (U, 0), (U, h2t.MSTATUS_TW))],
                         [h2t.Stall, h2t.Stall, h2t.Stall, h2t.Trap])
        self.assertIs(stall(M, 0, pending=True), h2t.Retire)                # nothing to wait for

    def test_halt_mode(self):
        word = 0xFFFFFFFF
        for code, halt in ((word, (1, 4, 0)), (EBREAK, (9, 4, 0)), (ECALL, (8, 4, 0)), (imm(3, 1, 2, 0, 0x100), (6, 4, 0x100)), (imm(3, 1, 2, 0, 2), (4, 4, 2)),
                           (reg(0x23, 2, 2, 0, 0), (5, 4, 2)), (reg(0x23, 0, 2, 0, 0), (7, 4, 0)), (0x0020006F, (2, 4, 6))):
            machine = self.machine(nop(), code, halt_on_trap=True)
            machine.step()
            self.assertIsNone(machine.step())
            self.assertEqual((machine.halt, machine.halt_cause, machine.fault_pc, machine.fault_addr), (halt, *halt), hex(code))
            self.assertIsNone(machine.step())
            self.assertEqual((machine.mcycle, machine.trap_seen, machine.csr["mcause"]), (2, False, 0))

    def test_an_image_outside_the_instruction_memory(self):
        for enforce, record in ((True, h2t.Trap(1, 0x80000000, 0x80000000, M)), (False, h2t.Retire(0x80000000, nop(), 0, 0, M))):
            self.assertEqual(self.machine(nop(), base=0x80000000, enforce_map=enforce).step(), record)

    def test_multiply_is_left_to_the_core(self):
        machine = self.machine(*load_value(1, -6), *load_value(2, 7), reg(0x33, 3, 0, 1, 2, 1), reg(0x33, 4, 4, 1, 2, 1))
        for _ in range(6):
            self.assertIsInstance(machine.step(), h2t.Retire)
        self.assertEqual((machine.registers[3], machine.registers[4]), (-42 & ALL, 0))


if __name__ == "__main__":
    unittest.main()
