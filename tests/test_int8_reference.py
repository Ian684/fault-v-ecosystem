import sys
from pathlib import Path
import unittest

try:
    import numpy as np
except ModuleNotFoundError:  # The minimal host environment has no numpy; the Linux host suite runs these.
    np = None

if np is not None:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "packages/fault-lab"))
    from int8_reference import (confusion, float_forward, float_head, integer_head, integer_layers, macro_f1,  # noqa: E402
                                relu_rqnt8, windows_at)


@unittest.skipIf(np is None, "numpy is not installed in this interpreter")
class Int8ReferenceTest(unittest.TestCase):
    def test_rqnt8_rounds_half_away_from_zero_then_clamps(self):
        # acc*M = 3, 5, -3, 1000; shift 1 -> 1.5 -> 2, 2.5 -> 3, -1.5 -> -2 -> relu 0, 500 -> 127
        self.assertEqual(relu_rqnt8(np.array([3, 5, -3, 1000]), 1, 1).tolist(), [2, 3, 0, 127])
        for multiplier, shift in ((1 << 15, 1), (0, 1), (1, 0), (1, 32)):
            with self.assertRaisesRegex(ValueError, "outside the RQNT8 fields"):
                relu_rqnt8(np.array([1]), multiplier, shift)
        self.assertEqual(relu_rqnt8(np.array([(1 << 47) - 1, 3 << 30]), (1 << 15) - 1, 31).tolist(), [127, 127])
        self.assertEqual(relu_rqnt8(np.array([3 << 30]), 1, 31).tolist(), [2])
        for value in (1 << 47, -(1 << 47)):
            with self.assertRaisesRegex(OverflowError, "48-bit"):
                relu_rqnt8(np.array([0, value]), 1, 1)

    @staticmethod
    def layer(**changes):
        return {"cin": 1, "cout": 1, "k": 2, "s": 2, "weight": [[[2, 1]]], "bias": [0], "M": 1, "shift": 1} | changes

    def test_layers_that_do_not_fit(self):
        run = integer_layers
        self.assertEqual(run({"convs": [self.layer(weight=[[[127, -127]]])]}, np.array([[1, 2]])).tolist(), [[[64]]])
        for changes, message in (({"weight": [[[2, 1, 0]]]}, "weight shape or INT8"), ({"weight": [[[2, -128]]]}, "weight shape or INT8"),
                                 ({"weight": [[[2, 1], [2, 1]]], "cin": 2}, "does not match its input"),
                                 ({"s": 3}, "does not match its input")):
            with self.subTest(changes), self.assertRaisesRegex(ValueError, message):
                run({"convs": [self.layer(**changes)]}, np.array([[1, 2, 3, 4, 5, 6]]))

    def test_windows_that_do_not_exist(self):
        model, frames = {"convs": [self.layer()], "arch": {"window": 4}}, np.array([[[1, 2, 3]]])
        self.assertEqual([block.tolist() for block in windows_at(model, frames, [1, 3, 5])], [[[[0, 1]]], [[[1, 2]]], [[[2, 3]]]])
        for end, error in ((2, ValueError), (7, IndexError)):
            with self.subTest(end), self.assertRaises(error):
                windows_at(model, frames, [end])
        with self.assertRaisesRegex(ValueError, "not a multiple"):
            windows_at({**model, "arch": {"window": 5}}, frames, [3])

    def test_logits_stay_in_32_bits(self):
        model = {"fc1": {"weight": [[1]], "bias": [0], "M": 1, "shift": 1}, "fc2": {"weight": [[0], [0]], "bias": [0, (1 << 31) - 1]}}
        self.assertEqual(integer_head(model, np.array([[[1]]]))[0].tolist(), [[0, (1 << 31) - 1]])
        model["fc2"]["bias"] = [0, 1 << 31]
        with self.assertRaisesRegex(OverflowError, "int32"):
            integer_head(model, np.array([[[1]]]))

    def test_float_network(self):
        # PyTorch order, oldest sample first: output n = 2 x[2n] - x[2n+1] + 0.5, then ReLU. The head sees the last two frames.
        state = {"convs.0.weight": np.array([[[2.0, -1.0]]]), "convs.0.bias": np.array([0.5]), "fc2.weight": np.array([[1.0], [-1.0]]),
                 "fc2.bias": np.array([0.0, 1.0]), "fc1.bias": np.array([0.25])}
        frames = float_forward(state, [{"k": 2, "s": 2}], np.array([[1.0, 2.0, 3.0, 1.0, 0.0, 4.0]]))
        self.assertEqual(frames.tolist(), [[[0.5, 5.5, 0.0]]])
        for head, weight, hidden in (("gap", [[2.0]], 2 * 2.75 + 0.25), ("flat", [[2.0, 1.0]], 2 * 5.5 + 0.25)):
            state["fc1.weight"] = np.array(weight)
            self.assertEqual(float_head(state, frames, 2, head).tolist(), [[hidden, 1 - hidden]])

    def test_causal_layers_read_zero_before_the_stream(self):
        # One layer k=2, s=1, taps reversed: tap 0 is the newest sample. Output n = 2*x[n] + 1*x[n-1].
        model = {"convs": [{"cin": 1, "cout": 1, "k": 2, "s": 1, "weight": [[[2, 1]]], "bias": [0], "M": 16384, "shift": 14}],
                 "arch": {"window": 2},
                 "fc1": {"weight": [[1, 0]], "bias": [0], "M": 16384, "shift": 14},
                 "fc2": {"weight": [[1], [-1]], "bias": [0, 0]}}
        frames = integer_layers(model, np.array([[3, 4, 5]]))
        self.assertEqual(frames.tolist(), [[[6, 11, 14]]])
        cold = windows_at(model, frames, [0])[0]
        self.assertEqual(cold.tolist(), [[[0, 6]]])
        logits, cls, hidden = integer_head(model, windows_at(model, frames, [2])[0])
        self.assertEqual((hidden.tolist(), logits.tolist(), cls.tolist()), ([[11]], [[11, -11]], [0]))

    def test_ties_choose_the_lowest_class_and_metrics(self):
        model = {"fc1": {"weight": [[1]], "bias": [0], "M": 16384, "shift": 14, "input": "frame_sum"},
                 "fc2": {"weight": [[1], [1]], "bias": [0, 0]}}
        _, cls, _ = integer_head(model, np.array([[[1, 2]]]))
        self.assertEqual(cls.tolist(), [0])
        matrix = confusion([0, 1, 1], [0, 1, 0], 2)
        self.assertEqual(matrix.tolist(), [[1, 0], [1, 1]])
        self.assertAlmostEqual(macro_f1(matrix), (2 / 3 + 2 / 3) / 2)
        self.assertEqual(macro_f1(np.array([[3, 0], [0, 0]])), 0.5)             # a class without a sample or an answer counts 0


if __name__ == "__main__":
    unittest.main()
