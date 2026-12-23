"""The longest time of a 2.0 image (fv v2 time). tests/fuzz_time_v2.py compares it with many more networks and streams."""
import json
from pathlib import Path
import random
import re
import sys
from types import SimpleNamespace
import unittest
from unittest import mock

try:
    import numpy  # noqa: F401
except ModuleNotFoundError:
    raise unittest.SkipTest("numpy is not installed in this interpreter") from None

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests"), *(str(ROOT / "packages" / name) for name in ("fault-cc", "fault-sim", "fault-nn"))]
import fuzz_time_v2  # noqa: E402
import fv  # noqa: E402
import native_onnx  # noqa: E402
import time_v2  # noqa: E402
from v2_timed import ClockedMachine  # noqa: E402

RUN = ROOT / "evidence/k7-v2-nn-20261223T094515Z-ba8ad617"
MODELS = ROOT / "evidence/k8-scenario-b-onnx-20261207T123622Z-da4c8ddb"
BOARD = ROOT / "evidence/k7-v2-board-20261223T105430Z-f9d0459b"
MASK = 0xFFFFFFFF


def words(path):
    return [int(word, 16) for word in path.read_text().split()]


class LongestTime(unittest.TestCase):
    def division(self, dividend, divisor, start=0):
        """(quotient or remainder, cycles) of libgcc's code on the clock of FaultSim."""
        code = time_v2.DIVISION + (0,) * 13 + time_v2.REMAINDER
        machine = ClockedMachine(code, SimpleNamespace())
        machine.pc = start
        machine.registers[1], machine.registers[10], machine.registers[11] = 0x1000, dividend, divisor
        while machine.pc != 0x1000:
            self.assertIsNotNone(machine.step(), machine.halt)
        return machine.registers[10], machine.cycle

    def test_no_division_takes_longer(self):
        rng = random.Random(2)
        for number in range(3000):
            divisor = rng.randrange(1, 1 << rng.randint(1, 32))
            dividend = rng.choice((MASK, MASK - rng.randrange(1000), rng.randrange(1 << 32), 0))
            quotient, cycles = self.division(dividend, divisor)
            self.assertEqual(quotient, dividend // divisor)
            self.assertLessEqual(cycles, time_v2.longest_division(divisor), (dividend, divisor))
        for shift in range(32):                            # a quotient of ones only: the bound is reached
            self.assertEqual(self.division(MASK, 1 << shift)[1], time_v2.longest_division(1 << shift))

    def test_no_remainder_takes_longer(self):
        rng = random.Random(3)
        start = 4 * 31
        for _ in range(1000):
            divisor, dividend = rng.randrange(1, 1 << rng.randint(1, 31)), rng.randrange(1 << 32)
            number = dividend - (dividend >> 31 << 32)
            wanted = abs(number) % divisor * (-1 if number < 0 else 1) & MASK
            found, cycles = self.division(dividend, divisor, start)
            self.assertEqual(found, wanted)
            self.assertLessEqual(cycles, time_v2.longest_division(divisor) + 42)

    def test_random_programs_stay_inside_the_analysis(self):
        wrong, shown = fuzz_time_v2.programs("unit", 60)
        self.assertEqual(wrong, [])
        self.assertIn("the shorter side of a decision counts", shown)

    def test_a_command_counts_with_its_longest_time(self):
        """The same command word can take a different time later, when its windows start at another place."""
        with mock.patch.object(time_v2.ClockedSequencer, "__init__", lambda self: None), \
                mock.patch.object(time_v2.ClockedSequencer, "command", side_effect=[5, 9, 7, 3]):
            sequencer = time_v2.NotingSequencer()
            for word in (0x10001, 0x10002, 0x10003, 0x20001):
                sequencer.command(word)
        self.assertEqual(sequencer.longest, {1: 9, 2: 3})

    def test_what_changes_in_every_turn_becomes_unknown(self):
        """The more general value has both values and every one above the lowest bit that changed."""
        rng = random.Random(4)
        for _ in range(2000):
            one, unknown, other = rng.randrange(1 << 32), rng.randrange(1 << 32) & rng.randrange(1 << 32), rng.randrange(1 << 32)
            before, value = (one & ~unknown, unknown, None), time_v2.known(rng.choice((one, one + 65536, other)))
            wide = time_v2.widened(before, value)
            self.assertTrue(time_v2.covers(wide, before) and time_v2.covers(wide, value))
            self.assertEqual(wide[0] & wide[1], 0)
        self.assertEqual(time_v2.widened(time_v2.known(0x30007), time_v2.known(0x40007)), (0x7, 0xFFFF0000, None))

    def test_recorded_networks(self):
        """The RTL runs of these images stay below the bound, and the bound is not far away."""
        receipt = json.loads((RUN / "receipt.json").read_text(encoding="utf-8"))
        manifest = fv.staged_v2_target(receipt["target"], True)[1]
        for case, bound in (("pu3_flat", (10360, 11194, 10131)), ("pu3_gap", (75601, 76897, 75844)), ("pu3_gap-fast_gap", (31499, 27709, 26656))):
            row = receipt["models"][case]
            ir = native_onnx.import_model(MODELS / row["model"] / "model.onnx")
            image = {"variant": row["firmware_variant"], "hop": row["hop"], "epoch_at": row["epoch_at"], "classes": ir["classes"]}
            loads = list(zip(words(RUN / case / "load_addr.hex"), words(RUN / case / "load_word.hex"), strict=True))
            report = time_v2.report(ir, image, loads, manifest, 64000)
            stamps = [int(stamp) for stamp in re.findall(r"V2_OUT 0 \d+ (\d+) \w{8}", (RUN / case / "verilator-run.stdout").read_text())]
            ends = stamps[len(ir["classes"]) + 1::len(ir["classes"]) + 2]
            ends = ends[len(ends) // 2:]                   # the first hops wait for the input of the bench
            with self.subTest(case=case):
                self.assertEqual(report["result"], "BOUNDED", report)
                longest = report["longest_cycles"]
                self.assertEqual((longest["first_hop"], longest["hop"], longest["after_input"]), bound)
                self.assertLess(max(b - a for a, b in zip(ends, ends[1:])), longest["hop"])
                sensor = report["sensor"]
                self.assertEqual(sensor["in_time"], longest["hop"] / manifest["board"]["fclk0_mhz"] / 1000 <= row["hop"] / 64)
                at_the_limit = time_v2.report(ir, image, loads, manifest, sensor["highest_sample_rate"])["sensor"]
                self.assertTrue(at_the_limit["in_time"] and at_the_limit["load_percent"] > 99)
            if case == "pu3_gap":                          # slower than the host of the board, so its stamps show its own time
                boots = [event for event in map(json.loads, (BOARD / "pu3_gap.jsonl").read_text().splitlines()) if event["event"] == "boot"]
                for boot in boots:
                    ends = [stamp for stamp, _ in boot["entries"]][len(ir["classes"]) + 1::len(ir["classes"]) + 2]
                    self.assertEqual(max(b - a for a, b in zip(ends, ends[1:])), 72583)
                    self.assertLess(72583, longest["hop"])
                self.assertEqual(len(boots), 2)
        image["variant"], image["epoch_at"] = "epoch", 3
        self.assertEqual(time_v2.report(ir, image, loads, manifest)["result"], "NOT_BOUNDED")

    def test_an_image_that_does_not_fit_the_analysis_gets_no_bound(self):
        """Nothing is guessed: a program that polls a register of the host, and one that jumps to an address from the input."""
        manifest = fv.staged_v2_target("fv2-pynq-k4_75", True)[1]
        head = [0x200021B7, 0x0001A403]                    # x3 = stream registers, x8 = input word
        for name, code in (("input level", [0x0041A483]), ("jump", [0x00040067]), ("store", [0x00842023])):
            with self.subTest(name):
                bus = fuzz_time_v2.ClockedBus(manifest)
                bus.sequencer = time_v2.NotingSequencer(bus.memory, 0x10000000, 0)
                walk = time_v2.Walk({"classes": []}, [(4 * i, word) for i, word in enumerate(head + code)], bus)
                with self.assertRaises(time_v2.Unbounded):
                    walk.hop()


if __name__ == "__main__":
    unittest.main()
