"""The twelve custom instructions against formulas written a second time from the RTL, with byte unpacking and exact fractions."""
from fractions import Fraction
from math import floor
import random
import struct
import unittest

from fv import ROOT, load_profile
from run_sdk_smoke import module_at

EDGES = (0, 1, 3, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFF, 0x80808080, 0x7F7F7F7F, 0x80008000, 0x00010001, 0x0001FFFF)


def clip(value, low, high):
    return low if value < low else high if value > high else value


def expected(name, a, b, old):
    """Result of `name` as an unsigned word."""
    raw = struct.pack("<II", a, b)
    a8, b8 = struct.unpack("<4b4b", raw)[:4], struct.unpack("<4b4b", raw)[4:]
    (a0, a1, b0, b1), (a32, b32) = struct.unpack("<4h", raw), struct.unpack("<2i", raw)
    nibbles = [[int.from_bytes(struct.pack("b", (byte << shift & 255) - (byte << shift & 128) * 2), "little", signed=True) >> 4
                for byte in raw[start:start + 4] for shift in (4, 0)] for start in (0, 4)]
    scaled = Fraction(a32 * b0, 2 ** (b >> 16 & 31))
    rounded = floor(abs(scaled) + Fraction(1, 2)) * (-1 if scaled < 0 else 1)           # half away from zero
    zero_point = (b >> 21 & 255) - 256 * (b >> 28 & 1)
    value = {
        "DOT4": sum(map(int.__mul__, a8, b8)),
        "DOT4ACC": sum(map(int.__mul__, a8, b8)) + old,
        "DOT4SU": sum(map(int.__mul__, a8, raw[4:])),
        "DOT8": sum(map(int.__mul__, *nibbles)),
        "MUL16": a0 * b0,
        "MAC16": a0 * b0 + old,
        "DOT2SAT": clip(a0 * b0 + a1 * b1, -2 ** 31, 2 ** 31 - 1),
        "ADDSAT": clip(a32 + b32, -2 ** 31, 2 ** 31 - 1),
        "ADD8SAT": int.from_bytes(struct.pack("4b", *(clip(x + y, -128, 127) for x, y in zip(a8, b8))), "little"),
        "SUB8SAT": int.from_bytes(struct.pack("4b", *(clip(x - y, -128, 127) for x, y in zip(a8, b8))), "little"),
        "QNT8": clip(floor(Fraction(a32, 2 ** (b & 31))), -128, 127),
        "RQNT8": clip(rounded + zero_point, -128, 127),
    }[name]
    return value % 2 ** 32


class CustomInstructionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.model = module_at("custom_model", ROOT / "packages/fault-sim/custom.py")
        cls.names = [op["name"] for op in load_profile("fv1-asic-core")[0]["isa"]["custom"]]

    def test_every_instruction_equals_the_second_formula(self):
        self.assertEqual(len(self.names), 12)
        randomizer = random.Random(20261223)
        cases = [(a, b, EDGES[(i + j) % len(EDGES)]) for i, a in enumerate(EDGES) for j, b in enumerate(EDGES)]
        cases += [(a, 0x00010001, 0) for a in (1, 3, 0xFFFFFFFF, 0xFFFFFFFD)]           # exact halves for RQNT8
        cases += [tuple(randomizer.getrandbits(32) for _ in range(3)) for _ in range(500)]
        # Small operands, so that the 8-bit results are not almost always saturated.
        cases += [(randomizer.randrange(-2000, 2000) % 2 ** 32, randomizer.randrange(0, 256) << 21 | randomizer.randrange(0, 8) << 16
                   | randomizer.randrange(-3, 4) % 65536, randomizer.getrandbits(32)) for _ in range(500)]
        for name in self.names:
            wrong = [case for case in cases if self.model.execute_custom(name, *case) != expected(name, *case)]
            self.assertEqual(wrong[:3], [], name)

    def test_operands_must_be_words_and_the_instruction_known(self):
        for bad in ((-1, 0, 0), (0, 2 ** 32, 0), (0, 0, 1.0), (True, 0, 0)):
            with self.subTest(operands=bad), self.assertRaisesRegex(ValueError, "three unsigned 32-bit"):
                self.model.execute_custom("DOT4", *bad)
        with self.assertRaisesRegex(ValueError, "UNSUPPORTED_OP: DOT16"):
            self.model.execute_custom("DOT16", 0, 0, 0)
