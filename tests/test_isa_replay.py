"""The instruction semantics of FaultSim against the archived RTL logs of the directed programs, for both v1 targets."""
import json
import unittest

from fv import ROOT
from isa_cases import EBREAK, cases, imm
from run_rtl_directed import TARGETS, compare, expected_vectors
from run_sdk_smoke import module_at

ARCHIVE = ROOT / "evidence/k2-isa-20261203T105153Z-b6295ba7"
core = module_at("replayed_core", ROOT / "packages/fault-sim/core.py")


class ReplayTests(unittest.TestCase):
    def test_every_directed_program_equals_the_rtl(self):
        vectors = [(row["name"], row["program"]) for row in json.loads((ARCHIVE / "cases.json").read_bytes())]
        self.assertEqual(vectors, [(name, program) for name, program in cases()])
        expected = expected_vectors(vectors)
        results = json.loads((ARCHIVE / "receipt.json").read_bytes())["results"]
        self.assertEqual({row["target"] for row in results}, set(TARGETS))
        for row in results:
            log = (ARCHIVE / row["target"] / "xsim.stdout").read_text(encoding="utf-8")
            self.assertEqual(compare(log, vectors, expected), row["commit_and_write_records"], row["target"])


class MachineTests(unittest.TestCase):
    def test_nothing_happens_after_the_halt(self):
        machine = core.Machine([EBREAK, EBREAK])
        self.assertIsNone(machine.step())
        machine.pc = 4
        self.assertIsNone(machine.step())
        self.assertEqual(machine.halt, (9, 0, 0))

    def test_fetch_outside_the_program(self):
        for pc, halt in ((0xFC, (3, 0xFC, 0xFC)), (0x108, (3, 0x108, 0x108)), (0x102, (2, 0x102, 0x102))):
            machine = core.Machine([EBREAK, EBREAK], base=0x100)
            machine.pc = pc
            machine.step()
            self.assertEqual(machine.halt, halt)

    def test_zmmul_adds_four_multiplications_and_nothing_else(self):
        left, right = 0xFFFFFFFA, 7                                                 # -6 or 2^32 - 6, and 7
        products = {0: -42 & 0xFFFFFFFF, 1: 0xFFFFFFFF, 2: 0xFFFFFFFF, 3: 6}        # mul, mulh, mulhsu, mulhu
        for opcode in range(3, 128, 4):
            for f3 in range(8):
                for f7 in (0, 1, 2, 32, 33, 127):
                    word = f7 << 25 | 2 << 20 | 1 << 15 | f3 << 12 | 3 << 7 | opcode
                    machines = [core.Machine([word], extensions=extensions) for extensions in ((), {"zmmul"})]
                    for machine in machines:
                        machine.registers[1:3] = left, right
                    plain, extended = ((machine.step(), machine.halt, machine.registers) for machine in machines)
                    if (opcode, f7) == (0x33, 1) and f3 < 4:
                        self.assertEqual((plain[1], extended[0]), ((1, 0, 0), (0, word, 3, products[f3], 1)))
                    else:
                        self.assertEqual(plain, extended, f"{word:08x}")

    def test_a_snapshot_fits_only_its_program(self):
        machine = core.Machine([imm(0x13, 1, 0, 0, 5), EBREAK], base=0x100)
        machine.step()
        state = machine.snapshot()
        other = core.Machine([imm(0x13, 1, 0, 0, 5), EBREAK], base=0x100)
        other.restore(state)
        self.assertEqual((other.pc, other.registers[1], other.halt), (0x104, 5, None))
        for change in (dict(words=(EBREAK,)), dict(base=0), dict(registers=(0,) * 31), dict(registers=(1,) + (0,) * 31)):
            with self.subTest(change), self.assertRaisesRegex(ValueError, "different image or has invalid x0"):
                other.restore(core.Snapshot(**{**{name: getattr(state, name) for name in ("words", "base", "pc", "registers", "halt", "bus")}, **change}))


if __name__ == "__main__":
    unittest.main()
