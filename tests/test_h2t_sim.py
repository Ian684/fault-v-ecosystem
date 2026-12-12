"""H2T functional model (packages/fault-sim/h2t.py) against v2/spec/h2t_arch.md v0.3 (hardware 7923f5b).

Two kinds of checks:
- Compatibility (spec §3.1, §9): with mfvhalt = 1 at reset every H2 ISA case behaves exactly as on the H2 model
  (`core.Machine`): same retirements, same halt tuple, same memory.
- Directed trap, CSR, PMP, timer, PLIC and divide cases, each with the value the spec requires written out here,
  not taken from the model.
"""
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "packages/fault-sim"))
sys.path.insert(0, str(ROOT / "tests"))
from bus import BusAccessError, Ram  # noqa: E402
import core  # noqa: E402
import h2t  # noqa: E402
from isa_cases import EBREAK, ECALL, INITIAL, RAM, cases, imm, load_value, reg, store  # noqa: E402
from soc import WordBus  # noqa: E402

MRET, WFI = 0x30200073, 0x10500073
MSTATUS, MIE, MTVEC, MCOUNTEREN, MSCRATCH, MEPC, MCAUSE, MTVAL, MIP = (
    0x300, 0x304, 0x305, 0x306, 0x340, 0x341, 0x342, 0x343, 0x344)
MFVHALT, MINSTRET, CYCLE, INSTRET = 0x7C0, 0xB02, 0xC00, 0xC02


def csr(f3, rd, rs1, address):
    return (address << 20) | (rs1 << 15) | (f3 << 12) | (rd << 7) | 0x73


def csrw(address, rs1):
    return csr(1, 0, rs1, address)


def csrr(rd, address):
    return csr(2, rd, 0, address)


def nop():
    return imm(0x13, 0, 0, 0, 0)


def ram():
    memory = Ram([(RAM, RAM + 16)])
    for index, word in enumerate(INITIAL):
        memory.write(RAM + 4 * index, word, 4)
    return memory


def at(words, index, size):
    """Pad `words` with nops so the next instruction lands at word `index` (handler placement)."""
    if len(words) > index:
        raise AssertionError("program overlaps the handler")
    return words + [nop()] * (index - len(words))


HANDLER = 64                    # word index of the trap handler in directed programs (byte 0x100)


def trap_prologue():
    """mtvec = handler, then clear HALT_ON_TRAP (spec §3.1)."""
    return [*load_value(5, HANDLER * 4), csrw(MTVEC, 5), csr(7, 0, 1, MFVHALT)]


def skip_handler():
    """Record mcause/mepc/mtval in x10..x12, return past the trapping instruction."""
    return [csrr(10, MCAUSE), csrr(11, MEPC), csrr(12, MTVAL), imm(0x13, 13, 0, 11, 4), csrw(MEPC, 13), MRET]


def run(words, steps=2000, **options):
    machine = h2t.H2TMachine(words, ram(), 0, **options)
    records = []
    for _ in range(steps):
        record = machine.step()
        if machine.halt is not None:
            break
        records.append(record)
    return machine, records


def until_trap(words, count=1, steps=2000, **options):
    """Run until the count-th trap is taken; registers then still hold what the handler saved for the one before."""
    machine = h2t.H2TMachine(words, ram(), 0, **options)
    traps = []
    for _ in range(steps):
        record = machine.step()
        if isinstance(record, h2t.Trap):
            traps.append(record)
            if len(traps) == count:
                return machine, traps
        if machine.halt is not None:
            break
    raise AssertionError(f"only {len(traps)} traps, halt {machine.halt}")


class CompatibilityTests(unittest.TestCase):
    def test_every_h2_case_behaves_as_h2_with_halt_on_trap(self):
        count = 0
        for name, program in cases():
            with self.subTest(name):
                h2_bus, h2t_bus = ram(), ram()
                expected, expected_halt = core.run(program, h2_bus, extensions={"zmmul"})
                machine = h2t.H2TMachine(program, h2t_bus)
                records = []
                while machine.halt is None:
                    records.append(machine.step())
                self.assertEqual([record[:4] for record in records if record], [commit[:4] for commit in expected])
                self.assertEqual(machine.halt, expected_halt)
                self.assertEqual(h2t_bus.words, h2_bus.words)
                # Halt mode writes no CSR (spec §3.1).
                self.assertEqual((machine.csr["mepc"], machine.csr["mcause"], machine.csr["mtval"]), (0, 0, 0))
                count += 1
        self.assertGreater(count, 190)


class TrapTests(unittest.TestCase):
    def test_ecall_traps_and_mret_returns(self):
        prologue = trap_prologue()
        ecall_pc = 4 * len(prologue)
        program = at([*prologue, ECALL, imm(0x13, 20, 0, 0, 7), EBREAK], HANDLER, 0) + skip_handler()
        machine, traps = until_trap(program, 2)
        self.assertEqual(traps[0], h2t.Trap(11, ecall_pc, 0, h2t.M))
        self.assertEqual(machine.registers[10:13], [11, ecall_pc, 0])     # what the handler read
        self.assertEqual(machine.registers[20], 7)                        # resumed after the ecall
        self.assertEqual(traps[1], h2t.Trap(3, ecall_pc + 8, ecall_pc + 8, h2t.M))
        # Entry of the second trap from M (after mret set MPP = U): MPP = M again, MPIE = MIE (0), MIE = 0.
        self.assertEqual(machine.csr["mstatus"] & 0x1888, 0x1800)

    def test_illegal_instruction_mtval_is_the_instruction(self):
        prologue = trap_prologue()
        program = at([*prologue, 0xFFFFFFFF, EBREAK], HANDLER, 0) + skip_handler()
        machine, traps = until_trap(program, 2)
        self.assertEqual(traps[0], h2t.Trap(2, 4 * len(prologue), 0xFFFFFFFF, h2t.M))
        self.assertEqual(machine.registers[10:13], [2, 4 * len(prologue), 0xFFFFFFFF])

    def test_ebreak_mtval_is_pc_and_misaligned_load_address(self):
        prologue = trap_prologue()
        program = at([*prologue, EBREAK, *load_value(6, RAM + 1), imm(3, 7, 2, 6, 0)], HANDLER, 0) + skip_handler()
        _, traps = until_trap(program, 2)
        ebreak_pc = 4 * len(prologue)
        self.assertEqual([(t.cause, t.tval) for t in traps], [(3, ebreak_pc), (4, RAM + 1)])

    def test_trapping_instruction_has_no_side_effect(self):
        # A store to an unmapped address must not write; a load must not write rd.
        program = at([*trap_prologue(), *load_value(6, RAM + 0x100), imm(0x13, 7, 0, 0, 99),
                      imm(3, 7, 2, 6, 0), store(2, 6, 7, 0), EBREAK], HANDLER, 0) + skip_handler()
        machine, traps = until_trap(program, 3)
        self.assertEqual([trap.cause for trap in traps], [5, 7, 3])
        self.assertEqual(machine.registers[7], 99)

    def test_halt_mode_writes_no_csr_and_takes_no_interrupt(self):
        program = [*load_value(5, 1 << 7), csrw(MIE, 5), csr(6, 0, 8, MSTATUS), imm(0x13, 1, 0, 0, 0), ECALL]
        machine = h2t.H2TMachine(program, ram())
        machine.clint.mtimecmp = 0                                       # MTIP pending from the start
        while machine.halt is None:
            self.assertNotIsInstance(machine.step(), h2t.Trap)
        self.assertEqual(machine.halt, (8, 4 * 5, 0))
        self.assertEqual((machine.csr["mepc"], machine.csr["mcause"]), (0, 0))
        self.assertTrue(machine.csr_read(MIP) & (1 << 7))                # still visible in mip


class V03Tests(unittest.TestCase):
    def test_device_reset_and_mtip(self):
        # §6.2 explicitly resets mtimecmp to zero. §5 derives MTIP from the comparison.
        machine = h2t.H2TMachine([nop()], halt_on_trap=False)
        self.assertEqual([machine.clint.read(offset) for offset in (0, 0x4000, 0x4004, 0xBFF8, 0xBFFC)], [0] * 5)
        offsets = [*range(4, 33, 4), 0x1000, 0x2000, 0x200000, 0x200004]
        self.assertEqual([machine.plic.read(offset) for offset in offsets], [0] * len(offsets))
        self.assertEqual(machine.plic.levels, [False] * 9)
        self.assertEqual(machine.plic.claimed, set())
        self.assertEqual(machine.csr_read(MIP), 0x80)
        self.assertEqual(machine.csr_read(MIE), 0)
        self.assertIsInstance(machine.step(), h2t.Retire)

    def test_menvcfg_csrs_are_writable_zero(self):
        # §3: CSRRW is legal but has no effect. Both reads and the CSRRW old value are zero.
        for address in (0x30A, 0x31A):
            with self.subTest(address=hex(address)):
                machine = h2t.H2TMachine([csrr(2, address), csr(1, 3, 1, address), csrr(4, address)],
                                         halt_on_trap=False)
                machine.registers[1:5] = [0xFFFFFFFF, 1, 1, 1]
                for _ in range(3):
                    self.assertIsInstance(machine.step(), h2t.Retire)
                self.assertEqual(machine.registers[2:5], [0, 0, 0])

    def test_plic_level_falls_before_claim(self):
        # §6.2: pending follows level until claim, and a claim returns 0 if no other source is pending.
        machine = h2t.H2TMachine([])
        plic = machine.plic
        plic.write(6 * 4, 3)
        plic.write(0x2000, 1 << 6)
        plic.levels[6] = True
        self.assertEqual(plic.read(0x1000), 0x40)
        self.assertEqual(machine.csr_read(MIP) & 0x800, 0x800)
        plic.levels[6] = False
        self.assertEqual(plic.read(0x1000), 0)
        self.assertEqual(machine.csr_read(MIP) & 0x800, 0)
        self.assertEqual(plic.read(0x200004), 0)

    def test_debug_outputs_latch_last_trap(self):
        # §8: mirror the exception first, then replace it with a timer interrupt (§5).
        machine = h2t.H2TMachine([nop(), 0xFFFFFFFF, csrw(MCAUSE, 5), nop()], halt_on_trap=False)
        machine.csr_write(MTVEC, 8)
        machine.registers[5] = 7

        def debug():
            return machine.trap_seen, machine.trap_cause, machine.halt_cause, machine.fault_pc, machine.fault_addr

        self.assertEqual(debug(), (False, 0, 0, 0, 0))
        machine.step()
        self.assertEqual(machine.step(), h2t.Trap(2, 4, 0xFFFFFFFF, 3))
        self.assertEqual(debug(), (True, 2, 1, 4, 0xFFFFFFFF))
        self.assertIsNone(machine.halt)
        self.assertIsInstance(machine.step(), h2t.Retire)
        self.assertEqual(machine.csr_read(MCAUSE), 7)
        self.assertEqual(debug(), (True, 2, 1, 4, 0xFFFFFFFF))
        machine.csr_write(MIE, 0x80)
        machine.csr_write(MSTATUS, 0x1808)
        self.assertEqual(machine.step(), h2t.Trap(0x80000007, 12, 0, 3))
        self.assertEqual(debug(), (True, 0x80000007, 0, 12, 0))
        self.assertIsNone(machine.halt)

    def test_fetch_outside_imem_even_with_pmp_execute_permission(self):
        # §2: a fetch may only target IMEM, regardless of PMP permissions.
        for address in (0x4000, 0x02000000, 0x0C000000, 0x10000000, 0x10010000, 0x20001000):
            with self.subTest(address=hex(address)):
                machine = h2t.H2TMachine([nop()], base=address, halt_on_trap=False)
                machine.pmp.write_addr(0, 0x3FFFFFFF)
                machine.pmp.write_cfg(0, 0x9D)  # Locked NAPOT RX across the physical map.
                self.assertEqual(machine.step(), h2t.Trap(1, address, address, 3))

    def test_sequencer_rejection_depends_on_halt_mode(self):
        # §2: H2 dispatches the narrow command before halting. Trap mode rejects before dispatch.
        class Sequencer:
            def __init__(self):
                self.commands = []

            def write(self, addr, value, size):
                self.commands.append((addr, value, size))
                raise BusAccessError("rejected sequencer store")

            def read(self, addr, size):
                raise AssertionError("read of write-only sequencer command dispatched")

        addr = 0x20001400
        for halt_on_trap in (True, False):
            with self.subTest(halt_on_trap=halt_on_trap):
                bus = Sequencer()
                machine = h2t.H2TMachine([store(0, 1, 2, 0)], bus, halt_on_trap=halt_on_trap)
                machine.registers[1:3] = [addr, 0xA5]
                record = machine.step()
                if halt_on_trap:
                    self.assertEqual(bus.commands, [(addr, 0xA5, 1)])
                    self.assertEqual(machine.halt, (7, 0, addr))
                else:
                    self.assertEqual(bus.commands, [])
                    self.assertEqual(record, h2t.Trap(7, 0, addr, 3))
        machine = h2t.H2TMachine([imm(3, 2, 2, 1, 0)], Sequencer(), halt_on_trap=False)
        machine.registers[1] = addr
        self.assertEqual(machine.step(), h2t.Trap(5, 0, addr, 3))

    def test_clint_plic_access_faults_in_trap_mode(self):
        # §2 and §4.1: byte, halfword and misaligned word operations all raise access faults.
        for base in (0x02000000, 0x0C000000):
            for f3, offset in ((0, 0), (1, 0), (1, 1), (2, 2)):
                for write in (False, True):
                    with self.subTest(base=hex(base), f3=f3, offset=offset, write=write):
                        word = store(f3, 1, 2, offset) if write else imm(3, 2, f3, 1, offset)
                        machine = h2t.H2TMachine([word], halt_on_trap=False)
                        machine.registers[1:3] = [base, 1]
                        self.assertEqual(machine.step(), h2t.Trap(7 if write else 5, 0, base + offset, 3))
                        self.assertEqual(machine.registers[2], 1)
                        self.assertEqual(machine.clint.msip, 0)

    def test_halt_mode_uses_h2_bus_and_alignment(self):
        # §2 and §3.1: CLINT and PLIC are absent on H2. H2 alignment still precedes the bus.
        for address in (0x02000000, 0x0C000000):
            for offset, halt_cause in ((0, 6), (2, 4)):
                with self.subTest(address=hex(address), offset=offset):
                    machine = h2t.H2TMachine([imm(3, 2, 2, 1, offset)], ram())
                    machine.registers[1] = address
                    self.assertIsNone(machine.step())
                    self.assertEqual(machine.halt, (halt_cause, 0, address + offset))
                    self.assertFalse(machine.trap_seen)

    def test_pmp_first_entry_matching_any_byte_wins(self):
        # §7: entry 0 matches only the final two bytes, so entry 1 cannot authorize the access.
        pmp = h2t.Pmp()
        pmp.write_addr(0, 0x10000004 >> 2)
        pmp.write_cfg(0, 0x11)  # NA4 R
        pmp.write_addr(1, 0x10000000 >> 2)
        pmp.write_cfg(1, 0x19)  # 8-byte NAPOT R
        for mode in (h2t.U, h2t.M):
            self.assertFalse(pmp.allows(0x10000002, 4, "r", mode))
            self.assertTrue(pmp.allows(0x10000000, 4, "r", mode))

    def test_dma_and_accelerator_use_h2_job_registers(self):
        # §2: both H2 job windows retain their 1.0 layout. Offset 8 is the RW source-A register.
        profile = json.loads((ROOT / "contracts/fv1-asic-core.json").read_bytes())
        for halt_on_trap in (True, False):
            for base in (0x20000300, 0x20000400):
                with self.subTest(halt_on_trap=halt_on_trap, base=hex(base)):
                    bus = WordBus(profile)
                    words = [store(2, 1, 2, 8), imm(3, 3, 2, 1, 8)]
                    machine = h2t.H2TMachine(words, bus, halt_on_trap=halt_on_trap)
                    machine.registers[1:3] = [base, 0x10000010]
                    self.assertIsInstance(machine.step(), h2t.Retire)
                    self.assertIsInstance(machine.step(), h2t.Retire)
                    self.assertEqual(machine.registers[3], 0x10000010)


class PrivilegeTests(unittest.TestCase):
    def enter_user(self, user_code):
        """M code: allow everything to U through PMP entry 15 (NAPOT, all of memory), mret into user_code."""
        user = 100
        program = [*trap_prologue(), *load_value(5, 0x3FFFFFFF), csrw(0x3BF, 5), *load_value(5, 0x1F << 24),
                   csrw(0x3A3, 5), *load_value(5, user * 4), csrw(MEPC, 5), *load_value(5, 0x1800), csr(3, 0, 5, MSTATUS),
                   MRET]
        program = at(program, HANDLER, 0) + skip_handler()
        return at(program, user, 0) + user_code

    def first_trap(self, program, steps=400):
        machine = h2t.H2TMachine(program, ram())
        for _ in range(steps):
            record = machine.step()
            if isinstance(record, h2t.Trap):
                return machine, record
        self.fail("no trap")

    def test_user_ecall_and_csr_privilege(self):
        machine, trap = self.first_trap(self.enter_user([ECALL]))
        self.assertEqual((trap.cause, trap.priv), (8, h2t.U))
        self.assertEqual(machine.csr["mstatus"] & 0x1800, 0)            # MPP = U
        machine, trap = self.first_trap(self.enter_user([csrr(1, MSTATUS)]))
        self.assertEqual((trap.cause, trap.tval), (2, csrr(1, MSTATUS)))
        machine, trap = self.first_trap(self.enter_user([MRET]))
        self.assertEqual(trap.cause, 2)

    def test_user_counter_needs_mcounteren(self):
        _, trap = self.first_trap(self.enter_user([csrr(1, CYCLE)]))
        self.assertEqual(trap.cause, 2)
        program = self.enter_user([csrr(1, INSTRET), ECALL])
        program[2:2] = []                                                  # (placement unchanged)
        machine = h2t.H2TMachine(program, ram())
        machine.csr["mcounteren"] = 0b100
        for _ in range(400):
            record = machine.step()
            if isinstance(record, h2t.Trap):
                break
        self.assertEqual(record.cause, 8)                                 # instret readable, then the ecall

    def test_user_wfi_follows_tw(self):
        machine = h2t.H2TMachine(self.enter_user([WFI, ECALL]), ram())
        machine.csr["mstatus"] |= h2t.MSTATUS_TW
        record = None
        for _ in range(400):
            record = machine.step()
            if isinstance(record, h2t.Trap):
                break
        self.assertEqual(record.cause, 2)

    def test_pmp_denies_user_load_and_not_machine(self):
        # Entry 0: NA4 over RAM word 0, no permissions; entry 15 allows the rest to U.
        user = [*load_value(6, RAM), imm(3, 7, 2, 6, 0)]
        program = self.enter_user(user)
        machine = h2t.H2TMachine(program, ram())
        machine.pmp.write_addr(0, RAM >> 2)
        machine.pmp.write_cfg(0, 0x10)                                     # A = NA4, R = W = X = 0
        for _ in range(400):
            record = machine.step()
            if isinstance(record, h2t.Trap):
                break
        self.assertEqual((record.cause, record.tval), (5, RAM))
        self.assertTrue(machine.pmp.allows(RAM, 4, "r", h2t.M))           # unlocked entries do not bind M
        machine.pmp.write_cfg(0, 0x90)                                     # locked: binds M too
        self.assertFalse(machine.pmp.allows(RAM, 4, "r", h2t.M))
        machine.pmp.write_cfg(0, 0x17)                                     # locked entries ignore writes
        self.assertEqual(machine.pmp.cfg[0], 0x90)

    def test_pmp_napot_tor_and_partial_match(self):
        pmp = h2t.Pmp()
        pmp.write_addr(0, (0x10000000 >> 2) | 0x3)                          # NAPOT, 32 bytes at 0x10000000
        pmp.write_cfg(0, 0x19)                                              # NAPOT + R
        self.assertEqual(pmp.range(0), (0x10000000, 0x10000020))
        self.assertTrue(pmp.allows(0x1000001C, 4, "r", h2t.U))
        self.assertFalse(pmp.allows(0x1000001E, 4, "r", h2t.U))            # partial match fails
        pmp.write_addr(15, 0x3FFFFFFF)
        pmp.write_cfg(15, 0x1F)                                             # a later entry allowing everything...
        self.assertFalse(pmp.allows(0x1000001E, 4, "r", h2t.U))            # ...does not rescue a partial match
        self.assertTrue(pmp.allows(0x1000001E, 2, "r", h2t.U))             # fully inside entry 0: allowed by it
        self.assertFalse(pmp.allows(0x1000001E, 4, "r", h2t.M))            # partial match fails in M-mode too
        pmp.write_cfg(15, 0)
        self.assertFalse(pmp.allows(0x10000000, 4, "w", h2t.U))
        pmp.write_addr(1, 0x10000040 >> 2)
        pmp.write_cfg(1, 0x0B)                                              # TOR + R + W from entry 0's address
        self.assertEqual(pmp.range(1), (0x10000000 | 0xC, 0x10000040))
        pmp.write_cfg(2, 0x02)                                              # R = 0, W = 1 is reserved: W cleared
        self.assertEqual(pmp.cfg[2], 0)


class InterruptTests(unittest.TestCase):
    def test_timer_interrupt_mepc_is_next_instruction(self):
        body = [*load_value(5, 1 << 7), csrw(MIE, 5), csr(6, 0, 8, MSTATUS)]
        loop = len(trap_prologue()) + len(body)
        program = at([*trap_prologue(), *body, imm(0x13, 20, 0, 20, 1), reg(0x6f, 0, 0, 0, 0) | 0], HANDLER, 0)
        program[loop + 1] = 0xFFDFF06F                                     # jal x0, -4 (loop on the addi)
        program += [csrr(10, MCAUSE), csrr(11, MEPC), *load_value(6, h2t.CLINT + 0x4004), *load_value(7, -1),
                    store(2, 6, 7, 0), MRET]
        machine = h2t.H2TMachine(program, ram())
        machine.clint.mtimecmp = 40
        trap = None
        for _ in range(400):
            record = machine.step()
            if isinstance(record, h2t.Trap):
                trap = record
                break
        self.assertEqual(trap.cause, 0x80000007)
        self.assertIn(trap.epc, (4 * loop, 4 * (loop + 1)))
        self.assertEqual(trap.tval, 0)

    def test_priority_mei_over_msi_over_mti(self):
        machine = h2t.H2TMachine([nop()] * 4, ram(), halt_on_trap=False)
        machine.csr["mie"] = 0x888
        machine.csr["mstatus"] |= h2t.MSTATUS_MIE
        machine.clint.mtimecmp, machine.clint.msip = 0, 1
        machine.plic.priority[3], machine.plic.enable, machine.plic.levels[3] = 2, 1 << 3, True
        self.assertEqual(machine.step().cause, 0x8000000B)
        machine.plic.levels[3] = False
        machine.csr["mstatus"] |= h2t.MSTATUS_MIE
        self.assertEqual(machine.step().cause, 0x80000003)
        machine.clint.msip = 0
        machine.csr["mstatus"] |= h2t.MSTATUS_MIE
        self.assertEqual(machine.step().cause, 0x80000007)

    def test_user_mode_takes_interrupts_regardless_of_mie(self):
        machine = h2t.H2TMachine([nop()] * 4, ram(), halt_on_trap=False)
        machine.mode, machine.csr["mie"] = h2t.U, 1 << 7
        machine.clint.mtimecmp = 0
        self.assertEqual(machine.step().cause, 0x80000007)

    def test_plic_threshold_claim_complete_and_level(self):
        plic = h2t.Plic()
        plic.priority[2], plic.priority[5], plic.enable = 1, 3, (1 << 2) | (1 << 5)
        plic.levels[2] = plic.levels[5] = True
        plic.threshold = 3
        self.assertFalse(plic.meip())                                      # priority 3 is not > 3
        plic.threshold = 1
        self.assertTrue(plic.meip())
        self.assertEqual(plic.read(0x200004), 5)                           # highest priority first
        self.assertEqual(plic.read(0x1000), 1 << 2)                        # claimed source is not pending
        self.assertFalse(plic.meip())                                      # source 2 is at the threshold
        self.assertEqual(plic.read(0x200004), 0)                           # ... so it is not claimable either
        plic.write(0x200004, 5)
        self.assertEqual(plic.read(0x1000), (1 << 2) | (1 << 5))           # level still high: pending again
        self.assertEqual(plic.read(0x1000), plic.read(0x1000))             # reads have no side effect

    def test_wfi_stalls_until_pending_then_retires(self):
        machine = h2t.H2TMachine([WFI, EBREAK], ram())
        machine.csr["mie"] = 1 << 7
        machine.clint.mtimecmp = 5
        steps = [machine.step() for _ in range(6)]
        self.assertTrue(all(isinstance(step, h2t.Stall) for step in steps[:4]))
        self.assertIsInstance(steps[4], h2t.Retire)
        self.assertEqual(machine.pc, 4)


class ReviewFixTests(unittest.TestCase):
    """Findings of the Codex review of the model (evidence/k5-h2t-review-codex-20261212/REVIEW.md)."""

    def test_wfi_retires_before_the_interrupt_it_wakes_for(self):
        # Spec §5: a stalled wfi retires when an enabled interrupt becomes pending; the trap saves mepc = wfi + 4.
        machine = h2t.H2TMachine([WFI, nop(), nop()], ram(), halt_on_trap=False)
        machine.csr["mie"], machine.csr["mstatus"] = 1 << 7, machine.csr["mstatus"] | h2t.MSTATUS_MIE
        machine.clint.mtimecmp = 3
        records = []
        while not records or not isinstance(records[-1], h2t.Trap):
            records.append(machine.step())
        self.assertIsInstance(records[0], h2t.Stall)
        retired = [r for r in records if isinstance(r, h2t.Retire)]
        trap = next(r for r in records if isinstance(r, h2t.Trap))
        self.assertEqual(retired[0].word, WFI)
        self.assertEqual((trap.cause, trap.epc), (0x80000007, 4))
        self.assertEqual(machine.minstret, 1)

    def test_counters_wrap_at_64_bits(self):
        machine = h2t.H2TMachine([nop()] * 4, ram())
        machine.clint.mtime, machine.clint.mtimecmp = (1 << 64) - 1, 5
        machine.step()
        self.assertEqual(machine.clint.mtime, 0)
        self.assertFalse(machine.mip() & (1 << 7))                        # 0 < mtimecmp after the wrap
        machine.csr_write(0xB00, MASK_ALL)
        machine.csr_write(0xB80, MASK_ALL)
        machine.step()
        self.assertEqual(machine.mcycle, 0)

    def test_mcycle_write_is_seen_by_next_instruction(self):
        program = [*load_value(5, 100), csrw(0xB00, 5), csrr(6, 0xB00), EBREAK]
        machine, _ = run(program)
        self.assertEqual(machine.registers[6], 100)

    def test_fetch_outside_imem_is_an_access_fault(self):
        # Spec §2: IMEM is 16 KiB at 0; fetch from elsewhere raises cause 1 with mtval = pc.
        machine = h2t.H2TMachine([nop()] * 8, ram(), base=0x4000 - 8, halt_on_trap=False)
        machine.pc = 0x4000 - 8
        self.assertIsInstance(machine.step(), h2t.Retire)
        self.assertIsInstance(machine.step(), h2t.Retire)
        self.assertEqual(machine.step(), h2t.Trap(1, 0x4000, 0x4000, h2t.M))


MASK_ALL = 0xFFFFFFFF


class CsrAndDivideTests(unittest.TestCase):
    def test_csr_rules(self):
        machine = h2t.H2TMachine([nop()], ram(), halt_on_trap=False)
        self.assertEqual(machine.csr_read(0x301), 0x40901100)
        with self.assertRaises(h2t.TrapRaised):
            machine.execute_csr(csrw(0xF11, 1), 0)                         # write to a read-only CSR
        self.assertEqual(machine.execute_csr(csr(2, 1, 0, 0xF13), 0), 0x00020001)   # csrrs x0: legal
        with self.assertRaises(h2t.TrapRaised):
            machine.execute_csr(csrr(1, 0x7FF), 0)                         # unimplemented CSR
        machine.csr_write(MSTATUS, 0xFFFFFFFF)
        self.assertEqual(machine.csr["mstatus"], 0x00221888)
        machine.csr_write(MSTATUS, 0x800)                                  # MPP = 01: keeps the old MPP
        self.assertEqual(machine.csr["mstatus"] & 0x1800, 0x1800)
        machine.csr_write(MTVEC, 0x1003)
        machine.csr_write(MEPC, 0x1003)
        self.assertEqual((machine.csr["mtvec"], machine.csr["mepc"]), (0x1000, 0x1000))
        machine.csr_write(MIP, 0xFFFFFFFF)
        self.assertEqual(machine.csr_read(MIP), 0x80)                     # writes cannot change reset MTIP
        self.assertEqual(machine.csr_read(MFVHALT), 0)

    def test_minstret_write_is_seen_by_next_instruction(self):
        program = [*load_value(5, 100), csrw(MINSTRET, 5), csrr(6, MINSTRET), EBREAK]
        machine, _ = run(program)
        self.assertEqual(machine.registers[6], 100)

    def test_divide_edge_cases(self):
        cases_ = [(4, 7, 2, 3), (4, -7 & 0xFFFFFFFF, 2, -3 & 0xFFFFFFFF), (4, 5, 0, 0xFFFFFFFF),
                  (4, 0x80000000, 0xFFFFFFFF, 0x80000000), (5, 7, 0, 0xFFFFFFFF), (5, 0xFFFFFFFF, 2, 0x7FFFFFFF),
                  (6, -7 & 0xFFFFFFFF, 2, -1 & 0xFFFFFFFF), (6, 5, 0, 5), (6, 0x80000000, 0xFFFFFFFF, 0),
                  (7, 7, 0, 7), (7, 0xFFFFFFFF, 10, 5)]
        for f3, left, right, wanted in cases_:
            with self.subTest((f3, left, right)):
                program = [*load_value(1, left), *load_value(2, right), reg(0x33, 3, f3, 1, 2, 1), EBREAK]
                machine, _ = run(program)
                self.assertEqual(machine.registers[3], wanted)


if __name__ == "__main__":
    unittest.main()
