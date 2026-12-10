import sys
from pathlib import Path
import unittest

try:
    import numpy as np
except ModuleNotFoundError:  # The minimal host environment has no numpy; the Linux host suite runs these.
    np = None

if np is not None:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "packages/fault-lab"))
    from int8_reference import confusion, integer_head, integer_layers, macro_f1, relu_rqnt8, windows_at  # noqa: E402


@unittest.skipIf(np is None, "numpy is not installed in this interpreter")
class Int8ReferenceTest(unittest.TestCase):
    def test_rqnt8_rounds_half_away_from_zero_then_clamps(self):
        # acc*M = 3, 5, -3, 1000; shift 1 -> 1.5 -> 2, 2.5 -> 3, -1.5 -> -2 -> relu 0, 500 -> 127
        self.assertEqual(relu_rqnt8(np.array([3, 5, -3, 1000]), 1, 1).tolist(), [2, 3, 0, 127])
        with self.assertRaises(ValueError):
            relu_rqnt8(np.array([1]), 1 << 15, 1)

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


if __name__ == "__main__":
    unittest.main()
