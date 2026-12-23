"""The 2.0 clock of FaultSim against the cycle stamps that the RTL recorded. tests/run_v2_timed.py compares every retirement."""
from pathlib import Path
import random
import re
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "packages/fault-sim")]
import fv  # noqa: E402
from v2_timed import ClockedBus, ClockedMachine, engine_cycles, hop_times  # noqa: E402

RUNS = {"fv2-pynq-k4_75": "k7-v2-nn-20261223T094515Z-ba8ad617", "fv2-pynq-h2t-k4_62": "k7-v2-nn-20261223T094515Z-7e844469"}
CASES = ("pu3_flat", "pu3_flat-dense", "pu3_gap", "pu3_gap-epoch", "pu3_gap-fast_gap", "kws10_primary_flat")


def words(path):
    return [int(word, 16) for word in path.read_text().split()]


class ClockTest(unittest.TestCase):
    def test_stamps_of_the_recorded_rtl_runs(self):
        for target, run in RUNS.items():
            manifest = fv.staged_v2_target(target, True)[1]
            for case in CASES if target == "fv2-pynq-k4_75" else CASES[:2]:
                folder = ROOT / "evidence" / run / case
                found = re.findall(r"V2_OUT 0 \d+ (\d+) (\w{8})", (folder / "verilator-run.stdout").read_text())
                loads = list(zip(words(folder / "load_addr.hex"), words(folder / "load_word.hex"), strict=True))
                bus = ClockedBus(manifest, words(folder / "stream.hex"))
                for addr, word in loads:
                    if addr >= 0x10000000:
                        bus.memory.write(addr, word)
                machine = ClockedMachine([word for addr, word in loads if addr < 0x10000000], bus)
                while machine.step():
                    pass
                with self.subTest(target=target, case=case):
                    self.assertEqual(bus.output, [int(word, 16) for _, word in found])
                    size = next(i for i, word in enumerate(bus.output) if i and word >> 24 == 0xF2)
                    # The bench sends the input over AXI, so the first hops of a run wait for it and the later ones do not.
                    recorded = [int(stamp) for stamp, _ in found]
                    half = len(recorded) // 2 // size * size
                    self.assertEqual([stamp - bus.stamps[half] for stamp in bus.stamps[half:]],
                                     [stamp - recorded[half] for stamp in recorded[half:]])
                    times = hop_times(bus, size)
                    self.assertEqual(len(times), len(found) // size)
                    self.assertTrue(all(0 < time["after_input"] < time["hop"] for time in times))

    def test_engine_reads_and_writes_take_the_time_of_the_port(self):
        """Everything in one bank: each bias, weight word and written word needs the port for itself."""
        rng = random.Random(1)
        for _ in range(200):
            outputs, groups = rng.randint(1, 60), rng.randint(1, 4)
            with self.subTest(outputs=outputs, groups=groups):
                time = engine_cycles(0, groups, 300, 400, outputs, groups, False)
                self.assertGreaterEqual(time, outputs * (groups + 1) + 1 + 3)
                self.assertLessEqual(time, outputs * (groups + 2) + 4 + 3)
                self.assertLessEqual(engine_cycles(0, groups, 300, 1024, outputs, groups, False), time)


if __name__ == "__main__":
    unittest.main()
