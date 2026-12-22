"""The functional 2.0 sequencer: recorded RTL runs through `fv v2 sim`, and the rules of the RTL, one by one.

The expected causes are read from fv2_seq.sv, fv2_ring_chk.sv and fv2_dot_engine2.sv of hardware f7272017, not from the
model. tests/fuzz_v2_bound.py repeats all recorded runs and many random models.
"""
import json
from pathlib import Path
import re
import sys
import tempfile
from types import SimpleNamespace
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "packages/fault-cc"), str(ROOT / "packages/fault-sim")]
import fv  # noqa: E402
from bus import BusAccessError  # noqa: E402
import lower_v2  # noqa: E402
from seq_v2 import ModelBus, hop_records  # noqa: E402

TARGET = "fv2-pynq-k4_75"
RUNS = {"k7-v2-nn-20261210T144949Z-8bcd8c50": ("pu3_flat", "pu3_flat-dense", "pu3_gap-epoch", "pu3_gap-fast_gap"),
        "k7-v2-nn-20261219T140440Z-b849c0bb": ("pu3_gap",)}
EPOCH, INPUT, RUN, RELEASE = range(4)
STALE, OVERWRITE, ALIGN, ENGINE, BADCMD = range(1, 6)
LENGTH, RANGE, OVERLAP = 1, 2, 3


class CompiledModelTests(unittest.TestCase):
    def simulate(self, loads, stream, classes, target=TARGET, **options):
        entry, _ = fv.staged_v2_target(target, False)
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            (folder / "image.json").write_text(json.dumps({"target": target, "contract_sha256": entry["contract_sha256"],
                                                           "classes": classes}))
            (folder / "load.hex").write_text("".join(f"{addr:08x} {word:08x}\n" for addr, word in loads))
            (folder / "input.hex").write_text(stream)
            args = dict(action="sim", target=target, allow_staged_target=False, image_dir=folder,
                        input=folder / "input.hex", max_steps=None)
            return fv.run_v2(SimpleNamespace(**{**args, **options}))

    def test_recorded_rtl_runs_give_the_same_words(self):
        for run, cases in RUNS.items():
            target = json.loads((ROOT / "evidence" / run / "receipt.json").read_text(encoding="utf-8"))["target"]
            for case in cases:
                with self.subTest(run=run, case=case):
                    folder = ROOT / "evidence" / run / case
                    addresses, words = ([int(word, 16) for word in (folder / name).read_text().split()]
                                        for name in ("load_addr.hex", "load_word.hex"))
                    rtl = re.findall(r"^V2_OUT 0 \d+ \d+ (\w{8})", (folder / "verilator-run.stdout").read_text(), re.M)
                    classes = [f"class {i}" for i in range(rtl.index("f2000001") - 2)]
                    result, code = self.simulate(zip(addresses, words, strict=True), (folder / "stream.hex").read_text(),
                                                 classes, target)
                    self.assertEqual((code, result["sequencer_error"]), (0, None))
                    self.assertGreater(len(rtl), 40)
                    self.assertEqual(result["output"], rtl)
                    self.assertEqual([hop["hop"] for hop in result["hops"]], list(range(len(rtl) // (len(classes) + 2))))
                    self.assertEqual([classes.index(hop["class"]) for hop in result["hops"]],
                                     [int(word, 16) for word in rtl[len(classes) + 1::len(classes) + 2]])

    def test_only_waiting_for_input_is_a_normal_end(self):
        lui, wait, ebreak, forever = 0x20002537, 0x00052503, 0x00100073, 0x0000006F    # x10 = 0x20002000; x10 = input
        for program, code, cause in (([lui, wait], 0, 6), ([lui, ebreak], 1, 9), ([0x00002503], 1, 6)):
            result, exit_code = self.simulate([(4 * i, word) for i, word in enumerate(program)], "", ["a"])
            self.assertEqual((exit_code, result["halt"][0], result["hops"]), (code, cause, []))
        with self.assertRaisesRegex(ValueError, "did not stop within 50 instructions"):
            self.simulate([(0, forever)], "", ["a"], max_steps=50)
        for limit in (0, fv.V2_STEPS + 1):
            with self.assertRaisesRegex(ValueError, "max steps must be between"):
                self.simulate([(0, forever)], "", ["a"], max_steps=limit)

    def test_hop_records(self):
        words = [0xF2000007, 5, 0xFFFFFFFE, 0, 0xF2000008, 1, 2, 1, 0xF2000009]     # the last record is not complete
        self.assertEqual(hop_records(words, ["no", "yes"]), [{"hop": 7, "logits": [5, -2], "class": "no"},
                                                             {"hop": 8, "logits": [1, 2], "class": "yes"}])
        for wrong in ([0xF1000000, 0, 0, 0], [0xF2000000, 0, 0, 2]):
            with self.assertRaisesRegex(ValueError, "does not start a hop record"):
                hop_records(wrong, ["no", "yes"])

    def test_streams_that_must_restart(self):
        for kind, stride, limit in (("state", 256, None), ("state", 192, 1 << 32), ("fast_gap", 256, 1 << 32)):
            self.assertEqual(lower_v2.restart_before({"stride": stride}, kind), limit)


class RuleTests(unittest.TestCase):
    """Rings: 0 has eight frames of four bytes, 1 two of four bytes, 2 eight of one byte, 4 four of two bytes; 3 is empty."""

    def setUp(self):
        self.bus = ModelBus(fv.staged_v2_target(TARGET, False)[1])
        for word in range(200):
            self.write(word, 0)
        for ring, geometry in {0: (0, 8, 4), 1: (16, 2, 4), 2: (24, 8, 1), 4: (32, 4, 2)}.items():
            for field, value in enumerate(geometry):
                self.config(4 * ring + field, value)
        self.entry(0)

    def write(self, word, value):
        self.bus.write(0x10000000 + 4 * word, value)

    def read(self, word):
        return self.bus.read(0x10000000 + 4 * word)

    def config(self, address, value):
        self.bus.write(0x20001000 + 4 * address, value)

    def entry(self, number, kind=0, source=0, target=1, relu=0, requantize=0, taps=1, stride=1, outputs=4, groups=1,
              weights=64, step=1, biases=80, scale=15 << 16 | 1 << 14, output=100, buffer=0):
        for field, value in enumerate((kind | source << 2 | target << 5 | relu << 8 | requantize << 9, taps | stride << 16,
                                       outputs | groups << 16, weights, step, biases, scale, output | buffer << 16)):
            self.config(0x40 + 8 * number + field, value)

    def command(self, operation, target=0, argument=0):
        self.bus.write(0x20001400, operation << 20 | target << 16 | argument)

    def state(self):
        """(cause, engine cause, finished engine jobs)"""
        word = self.bus.read(0x20001800)
        self.assertEqual(word >> 2 & 1, word >> 4 & 7 != 0)                         # the error bit
        self.assertFalse(word & 2)                                                   # never busy
        return word >> 4 & 7, word >> 8 & 7, self.bus.read(0x20001804)

    def expect(self, commands, *state):
        for command in commands:
            self.command(*command)
        self.assertEqual(self.state(), state)

    def rule(self, name, commands, *state, entry=None):
        with self.subTest(name):
            self.setUp()
            if entry is not None:
                self.entry(1, **entry)
            self.expect([(EPOCH,), *commands], *state)

    def test_commands_before_the_first_epoch(self):
        self.expect([(INPUT, 0, 1)], BADCMD, 0, 0)
        self.assertEqual(self.bus.read(0x20001800) & 1, 0)
        self.expect([(EPOCH,)], 0, 0, 0)
        self.assertEqual(self.bus.read(0x20001800), 1 << 16 | 1)

    def test_input_and_release(self):
        self.rule("all frames", [(INPUT, 0, 8)], 0, 0, 0)
        self.rule("more frames than the ring has", [(RELEASE, 0, 99), (INPUT, 0, 9)], OVERWRITE, 0, 0)
        self.rule("a frame that is still needed", [(INPUT, 0, 8), (INPUT, 0, 1)], OVERWRITE, 0, 0)
        self.rule("a released frame", [(INPUT, 0, 8), (RELEASE, 0, 1), (INPUT, 0, 1)], 0, 0, 0)
        self.rule("one frame too many", [(INPUT, 0, 8), (RELEASE, 0, 1), (INPUT, 0, 2)], OVERWRITE, 0, 0)
        for operation in (INPUT, RELEASE):
            self.rule("a ring that does not exist", [(operation, 5, 1)], BADCMD, 0, 0)
        self.rule("input to a ring without frames", [(INPUT, 3, 1)], BADCMD, 0, 0)
        self.rule("release of a ring without frames", [(RELEASE, 3, 1)], 0, 0, 0)

    def test_run(self):
        self.rule("an entry that does not exist", [(RUN, 8, 1)], BADCMD, 0, 0)
        self.rule("an entry that was not written", [(RUN, 1, 1)], BADCMD, 0, 0)
        self.rule("no certified head in this build", [(RUN, 1, 0)], BADCMD, 0, 0, entry=dict(kind=3))
        self.rule("two frames", [(INPUT, 0, 2), (RUN, 0, 2)], 0, 0, 2)
        self.rule("nothing to do", [(INPUT, 0, 2), (RUN, 0, 2), (RUN, 0, 2)], 0, 0, 2)
        self.rule("an end before the next frame", [(INPUT, 0, 2), (RUN, 0, 2), (RUN, 0, 1)], BADCMD, 0, 2)
        self.rule("input that did not arrive", [(INPUT, 0, 1), (RUN, 0, 2)], STALE, 0, 1)
        self.rule("a window that arrived in part", [(INPUT, 0, 1), (RUN, 1, 1)], STALE, 0, 0, entry=dict(taps=2, stride=2))
        self.rule("input that was replaced", [(RELEASE, 0, 16), (INPUT, 0, 8), (INPUT, 0, 1), (RUN, 0, 1)], STALE, 0, 0)
        self.rule("output that is still needed", [(INPUT, 0, 3), (RUN, 0, 3)], OVERWRITE, 0, 2)
        self.rule("released output", [(INPUT, 0, 3), (RUN, 0, 2), (RELEASE, 1, 1), (RUN, 0, 3)], 0, 0, 3)
        self.rule("input inside a word", [(INPUT, 2, 1), (RUN, 1, 1)], ALIGN, 0, 0, entry=dict(source=2, taps=4))
        self.rule("output inside a word", [(INPUT, 0, 2), (RUN, 1, 2)], ALIGN, 0, 1, entry=dict(target=4, outputs=2))
        self.rule("a dense head needs its window", [(RUN, 1)], 0, 0, 1, entry=dict(kind=1, taps=8, groups=8))
        self.rule("a dense window longer than the ring", [(RUN, 1)], STALE, 0, 0, entry=dict(kind=1, taps=9, groups=8))

    def test_configuration(self):
        for address in (3, *range(4 * 5, 0x40), *range(0x80, 0x100)):
            self.config(address, 0xFFFFFFFF)                  # words that the RTL does not store
        self.expect([(EPOCH,), (INPUT, 0, 1), (RUN, 0, 1)], 0, 0, 1)
        self.entry(7)
        self.expect([(INPUT, 0, 1), (RUN, 7, 2)], 0, 0, 2)
        for field in range(1, 8):                             # only word 0 makes an entry valid
            self.config(0x40 + 8 * 6 + field, 1)
        self.expect([(RUN, 6, 2)], BADCMD, 0, 2)
        self.config(4 * 4, 8190)                              # a ring that ends behind the address range
        with self.assertRaises(BusAccessError):
            self.command(EPOCH)

    def test_a_convolution_releases_the_input_behind_its_next_window(self):
        window = dict(taps=3, stride=2)                       # frame 0 reads -1..1 and frame 1 reads 1..3
        self.rule("up to the next window", [(INPUT, 0, 7), (RUN, 1, 2), (INPUT, 0, 4)], 0, 0, 2, entry=window)
        self.rule("but not more", [(INPUT, 0, 7), (RUN, 1, 2), (INPUT, 0, 5)], OVERWRITE, 0, 2, entry=window)
        head = dict(kind=1, taps=4, stride=1, groups=4)       # reads 4..7
        self.rule("a dense head too", [(INPUT, 0, 8), (RUN, 1), (INPUT, 0, 5)], 0, 0, 1, entry=head)
        self.rule("but not more either", [(INPUT, 0, 8), (RUN, 1), (INPUT, 0, 6)], OVERWRITE, 0, 1, entry=head)

    def test_engine_limits(self):
        buffer = dict(kind=2, buffer=8, output=100)
        for name, cause, change in (
                ("no input words", LENGTH, dict(groups=0)), ("too many input words", LENGTH, dict(groups=1025)),
                ("no outputs", LENGTH, dict(outputs=0)), ("too many outputs", LENGTH, dict(outputs=1025)),
                ("length before range", LENGTH, dict(groups=0, weights=8191)),
                ("weights behind the memory", RANGE, dict(weights=8189)), ("last weights", None, dict(weights=8188)),
                ("biases behind the memory", RANGE, dict(biases=8189)), ("input behind the memory", RANGE, dict(buffer=8192 - 2, groups=3)),
                ("output behind the memory", RANGE, dict(output=8189)),
                ("range before overlap", RANGE, dict(output=8189, weights=8189)),
                ("output over weights", OVERLAP, dict(output=61)), ("output behind weights", None, dict(output=68)),
                ("output over biases", OVERLAP, dict(output=83)), ("output before biases", None, dict(output=76)),
                ("output over input", OVERLAP, dict(output=5)), ("packed output is shorter", None, dict(output=7, requantize=1))):
            entry = {**buffer, **change}
            if name == "last weights":
                with self.subTest(name):                       # inside the address range, but no memory is there
                    self.setUp()
                    self.entry(1, **entry)
                    self.command(EPOCH)
                    with self.assertRaises(BusAccessError):
                        self.command(RUN, 1)
            else:
                self.rule(name, [(RUN, 1)], ENGINE if cause else 0, cause or 0, 1, entry=entry)
        ring = dict(kind=1, taps=1)
        self.rule("a window longer than its ring", [(RUN, 1)], ENGINE, RANGE, 1, entry=dict(ring, groups=9))
        self.setUp()
        for field, value in enumerate((24, 5, 1)):            # five bytes are one word, and frame -1 is behind it
            self.config(4 * 2 + field, value)
        self.entry(1, kind=1, source=2)
        self.expect([(EPOCH,), (RUN, 1)], ENGINE, RANGE, 1)
        self.rule("output over the ring", [(RUN, 1)], ENGINE, OVERLAP, 1, entry=dict(ring, output=7))
        self.rule("the whole ring counts as input", [(RUN, 1)], ENGINE, OVERLAP, 1, entry=dict(ring, output=0))

    def test_the_first_rule_that_fails_decides(self):
        self.rule("stale before overwrite", [(INPUT, 0, 2), (RUN, 0, 2), (RUN, 0, 3)], STALE, 0, 2)
        full = dict(source=2, taps=1, groups=2)               # frame 0 is aligned, frames 1 to 3 are not
        self.rule("overwrite before align", [(INPUT, 0, 2), (RUN, 0, 2), (INPUT, 2, 4), (RUN, 1, 3)], OVERWRITE, 0, 2,
                  entry=full)
        self.rule("align before engine", [(INPUT, 2, 2), (RUN, 1, 1)], ALIGN, 0, 0, entry=dict(source=2, taps=2, groups=0))

    def test_an_error_stays_until_the_next_epoch(self):
        self.expect([(EPOCH,), (INPUT, 0, 1), (RUN, 0, 2)], STALE, 0, 1)
        self.expect([(INPUT, 0, 1), (RUN, 0, 2), (RELEASE, 5), (RUN, 9)], STALE, 0, 1)
        self.expect([(EPOCH,), (INPUT, 0, 1), (RUN, 0, 1)], 0, 0, 2)
        self.assertEqual(self.bus.read(0x20001800) >> 16, 2)

    def test_an_epoch_clears_the_rings_and_nothing_else(self):
        for word in range(48):
            self.write(word, 0xFFFFFFFF)
        self.command(EPOCH)
        rings = [*range(0, 8), 16, 17, 24, 25, 32, 33]
        self.assertEqual([word for word in range(48) if self.read(word) == 0], rings)

    def test_one_job_by_hand(self):
        # 1*10 - 2*20 + 3*30 - 4*40 + 5 = -95; -95 / 2 = -47.5 is rounded away from zero to -48.
        for address, word in ((64, 0xFC03FE01), (80, 5), (8, 0x281E140A)):
            self.write(address, word)
        self.command(EPOCH)
        for options, word in ((dict(), 0xFFFFFFA1), (dict(requantize=1), 0xD0), (dict(requantize=1, relu=1), 0)):
            self.entry(1, kind=2, buffer=8, outputs=1, **options)
            self.expect([(RUN, 1)], 0, 0, self.state()[2] + 1)
            self.assertEqual(self.read(100), word)

    def test_frame_numbers_wrap_at_sixteen_bits(self):
        self.command(EPOCH)
        for frame in range(0, 65536 + 16, 2):                 # every input frame gives one output frame
            for command in ((INPUT, 0, 2), (RUN, 0, frame + 2 & 0xFFFF), (RELEASE, 1, frame + 2 & 0xFFFF)):
                self.command(*command)
        self.assertEqual(self.state(), (0, 0, 65536 + 16))

    def test_what_is_not_modelled_is_refused(self):
        for address in (0x20001808, 0x20001404):              # the cycle counter; cancel
            with self.assertRaises(BusAccessError):
                self.bus.read(address)
        for address, size in ((0x20001404, 4), (0x20001400, 1), (0x20001000, 2)):    # cancel; parts of a register
            with self.assertRaises(BusAccessError):
                self.bus.write(address, 1, size)
        with self.assertRaises(BusAccessError):
            self.bus.read(0x20001800, 1)
        self.command(EPOCH)
        self.entry(1, source=6)
        with self.assertRaises(BusAccessError):               # the RTL reads a ring that is not there
            self.command(RUN, 1, 1)


if __name__ == "__main__":
    unittest.main()
