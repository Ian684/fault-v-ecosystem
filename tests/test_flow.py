"""From a trained network to the board: fv v2 check, and the judgement of the board record.

The image and the board record are those of a real run (tests/run_flow_board.py), so no compiler and no board is needed."""
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest import mock

try:
    import onnx  # noqa: F401
except ModuleNotFoundError:
    raise unittest.SkipTest("onnx is not installed in this interpreter") from None

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests"),
                *(str(ROOT / "packages" / name) for name in ("fault-cc", "fault-sim", "fault-nn", "fault-sdk"))]
import check_v2  # noqa: E402
import fv  # noqa: E402
import run_flow_board  # noqa: E402
import trained_onnx  # noqa: E402

RUN = ROOT / "evidence/flow-board-20261223T144654Z-523e3cd7"
EXAMPLE = ROOT / "examples/bearing-alarm"
CLASSES = ["normal", "outer_race", "inner_race"]


def archived(name):
    return json.loads((RUN / name).read_bytes())


def rounded(value):
    """The value with 4 digits of every float: the others depend on the numpy of this computer."""
    if isinstance(value, dict):
        return {key: rounded(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [rounded(item) for item in value]
    return float(f"{value:.4g}") if isinstance(value, float) else value


class Check(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.raw, cls.data = (EXAMPLE / "network.onnx").read_bytes(), trained_onnx.load(EXAMPLE / "windows.npz")
        cls.manifest = fv.staged_v2_target("fv2-pynq-k4_75", True)[1]

    def compiled(self, network, hop, variant):
        """In place of the C compiler: the image of the board run, for the same network only."""
        self.assertEqual(rounded((network, hop, variant)), rounded((archived("network.json"), 256, "state")))
        loads = [tuple(int(part, 16) for part in line.split()) for line in (RUN / "load.hex").read_text(encoding="ascii").splitlines()]
        return archived("image.json"), loads, {"model_total": 7060, "model_capacity": 18432}

    def check(self, rate=16000, compile_image=None, data=None):
        with mock.patch.object(check_v2.prove_v2, "prove", return_value=({"result": "PROVEN"}, None)):      # test_the_bearing_alarm runs it
            return check_v2.check(self.raw, data or self.data, CLASSES, rate, None, None, compile_image or self.compiled, self.manifest)

    def test_the_bearing_alarm(self):
        steps = []
        report, network, files = check_v2.check(self.raw, self.data, CLASSES, 16000, None, None, self.compiled, self.manifest, steps.append)
        self.assertEqual(steps, ["import", "compile", "time", "proof", "replay"])
        self.assertTrue(report["ready"])
        before = archived("report.json")
        for name in ("import", "fits", "time", "proof", "replay"):
            self.assertEqual(rounded(report[name]), rounded(before[name]), name)
        self.assertEqual((report["replay"]["correct"], len(report["replay"]["windows"])), (15, 15))
        self.assertEqual([f"{word:08x}" for word in files["expected.hex"]], (RUN / "expected.hex").read_text().split())
        for hop in report["replay"]["hops"][1:]:
            self.assertLessEqual(hop["cycles"], report["time"]["longest_cycles"]["hop"])

    def test_too_slow_for_the_sensor(self):
        limit = archived("report.json")["time"]["sensor"]["highest_sample_rate"]
        self.assertEqual([self.check(rate)[0]["ready"] for rate in (limit, limit * 1.01)], [True, False])

    def test_a_network_that_does_not_fit(self):
        def full(*_):
            raise ValueError("over capacity: cannot place 'w0' (9 B) contiguously; model needs 20000 B of 18432 B")
        report, _, files = self.check(compile_image=full)
        self.assertEqual((report["fits"]["fits"], report["ready"], files), (False, False, {}))
        self.assertNotIn("replay", report)

        def broken(*_):
            raise ValueError("gcc is not there")
        with self.assertRaisesRegex(ValueError, "gcc is not there"):
            self.check(compile_image=broken)

    def test_windows_without_labels(self):
        report, _, _ = self.check(data=(self.data[0], None))
        self.assertEqual((report["replay"]["truth"], report["replay"]["correct"]), (None, None))
        self.assertEqual(report["replay"]["windows"], list(range(check_v2.LONGEST)))

    def test_bad_sample_rates(self):
        for rate in (0, -1, float("nan"), float("inf")):
            with self.assertRaisesRegex(ValueError, "sample rate"):
                self.check(rate)

    def test_suggested_hop(self):
        for window, stride, hop in ((1024, 64, 256), (16000, 64, 3968), (100, 50, 100), (30, 6, 12), (7, 7, 28)):
            self.assertEqual(check_v2.suggested_hop(window, stride), hop)
            self.assertFalse(hop % stride or hop % 4)


class Board(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.folder, self.scratch, self.commands = Path(temporary.name) / "check", Path(temporary.name) / "scratch", []
        (self.folder / "image").mkdir(parents=True)
        for name in run_flow_board.KEPT:
            (self.folder / name).write_bytes((RUN / Path(name).name).read_bytes())
        self.record, self.runner = (RUN / "board.jsonl").read_text(encoding="utf-8"), run_flow_board.board.RUNNER_SHA256

    def remote(self, command, timeout=300):
        self.commands.append(command.split()[0])
        return 0, {"sha256sum": self.runner + "  runner\n", "mktemp": "/home/xilinx/fv2_run_abcdefgh\n", "cat": self.record}.get(
            command.split()[0], ""), ""

    def run_board(self):
        with mock.patch.object(run_flow_board.board, "remote", self.remote), mock.patch.object(run_flow_board.board, "send"):
            return run_flow_board.run(self.folder, "flow-board-test", self.scratch)

    def test_the_recorded_run_passes(self):
        result, before = self.run_board(), archived("receipt.json")
        self.assertEqual({name: result[name] for name in ("verdict", "same_image", "answers", "boots")},
                         {name: before[name] for name in ("verdict", "same_image", "answers", "boots")})
        self.assertEqual(self.commands, ["sha256sum", "mktemp", "sudo", "cat", "rm"])

    def test_one_other_word_fails(self):
        events = [json.loads(line) for line in self.record.splitlines()]
        boot = next(event for event in events if event["event"] == "boot")
        boot["entries"][7][1] ^= 1
        self.record = "\n".join(map(json.dumps, events))
        self.assertEqual(self.run_board()["verdict"], "FAIL")

    def test_another_runner_is_not_started(self):
        self.runner = "0" * 64
        with self.assertRaisesRegex(ValueError, "not the reviewed one"):
            self.run_board()
        self.assertEqual(self.commands, ["sha256sum"])

    def test_an_expectation_that_is_not_the_model_is_refused(self):
        words = (self.folder / "expected.hex").read_text().split()
        (self.folder / "expected.hex").write_text("\n".join([words[0], "00000000", *words[2:]]) + "\n")
        with self.assertRaisesRegex(ValueError, "model reference differs"):
            self.run_board()
        self.assertEqual(self.commands, [])

    def test_no_record_is_an_error_and_the_folder_goes(self):
        self.record = ""
        with self.assertRaisesRegex(ValueError, "no record"):
            self.run_board()
        self.assertEqual(self.commands[-1], "rm")


if __name__ == "__main__":
    unittest.main()
