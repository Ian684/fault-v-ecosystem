"""FaultSim Zmmul and the 2.0 SDK opcode check (independent integer arithmetic as the oracle)."""
from pathlib import Path
import random
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "packages/fault-sim"))
sys.path.insert(0, str(ROOT / "packages/fault-sdk"))
from core import Machine, run  # noqa: E402
from build_v2 import illegal  # noqa: E402


def r_type(f7, rs2, rs1, f3, rd, opcode=0x33):
    return (f7 << 25) | (rs2 << 20) | (rs1 << 15) | (f3 << 12) | (rd << 7) | opcode


def s32(value):
    return value - (1 << 32) if value & 0x80000000 else value


class ZmmulTests(unittest.TestCase):
    def execute(self, f3, a, b, extensions=frozenset({"zmmul"})):
        machine = Machine([r_type(1, 2, 1, f3, 3), 0x00100073], extensions=extensions)
        machine.registers[1], machine.registers[2] = a, b
        machine.step()
        return machine

    def test_matches_integer_arithmetic(self):
        values = [0, 1, 2, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFF, 0x12345678, 0xDEADBEEF]
        rng = random.Random(7)
        values += [rng.getrandbits(32) for _ in range(40)]
        for a in values:
            for b in values[:12]:
                want = [(a * b) & 0xFFFFFFFF, ((s32(a) * s32(b)) >> 32) & 0xFFFFFFFF,
                        ((s32(a) * b) >> 32) & 0xFFFFFFFF, (a * b) >> 32]
                for f3 in range(4):
                    self.assertEqual(self.execute(f3, a, b).registers[3], want[f3], (f3, hex(a), hex(b)))

    def test_v1_decoder_and_divide_stay_illegal(self):
        self.assertEqual(self.execute(0, 3, 4, frozenset()).halt[0], 1)
        for f3 in range(4, 8):
            self.assertEqual(self.execute(f3, 3, 4).halt[0], 1)

    def test_unknown_extension_rejected(self):
        with self.assertRaises(ValueError):
            run([0x00100073], extensions={"m"})


class OpcodeCheckTests(unittest.TestCase):
    def test_accepts_target_isa(self):
        for word in (r_type(1, 2, 1, 0, 3), r_type(1, 2, 1, 3, 3), r_type(0, 2, 1, 0, 3, 0x0B),
                     r_type(1, 2, 1, 7, 3, 0x0B), 0x00100073, 0x00000073, 0x0FF0000F, 0x00000013):
            self.assertIsNone(illegal(word), hex(word))

    def test_rejects_outside_target_isa(self):
        for word in (r_type(1, 2, 1, 4, 3), r_type(1, 2, 1, 7, 3), r_type(0, 2, 1, 5, 3, 0x0B),
                     0x30200073, 0x0000100F, 0x00000001, 0x00002007):
            self.assertIsNotNone(illegal(word), hex(word))


if __name__ == "__main__":
    unittest.main()
