import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "packages/fault-nn"))
import stream_v2  # noqa: E402


def tiny(head):
    conv = {"taps": 2, "stride": 2, "input_channels": 1, "channels": 1, "weights": [[1, 1]], "bias": [0],
            "multiplier": 1, "shift": 1}
    fc1 = {"weights": [[1, 1]] if head == "flat" else [[2]], "bias": [0], "multiplier": 1, "shift": 1}
    fc2 = {"weights": [[1], [-1]], "bias": [0, 0]}
    return {"stride": 2, "frames": 2, "head": head, "convs": [conv], "fc1": fc1, "fc2": fc2}


class StreamReferenceTest(unittest.TestCase):
    def test_rqnt8_rounds_half_away_from_zero_and_clamps(self):
        self.assertEqual(stream_v2.rqnt8(3, 1, 1), 2)
        self.assertEqual(stream_v2.rqnt8(-3, 1, 1), -2)
        self.assertEqual(stream_v2.rqnt8(1 << 20, 1, 1), 127)
        self.assertEqual(stream_v2.rqnt8(-(1 << 20), 1, 1), -128)
        self.assertEqual(stream_v2.relu_rq(-5, 1, 1), 0)

    def test_causal_conv_zero_only_before_index_zero(self):
        layer = tiny("flat")["convs"][0]
        # outputs n read inputs 2n+1 and 2n; (a + b + 1) >> 1
        self.assertEqual(stream_v2.conv_layer([[4], [6], [8], [10]], layer), [[5], [9]])

    def test_cold_window_pads_frames_with_zero_and_ties_go_low(self):
        result = stream_v2.stream(tiny("flat"), [0, 0], 2)
        self.assertEqual(result, [([0, 0], 0, [0])])

    def test_epoch_restarts_history(self):
        ir = tiny("gap")
        x = [10, 10, 10, 10, 20, 20]
        restarted = stream_v2.stream(ir, x, 2, epoch_at=2)
        alone = stream_v2.stream(ir, x[4:], 2)
        self.assertEqual(restarted[2], alone[0])
        self.assertNotEqual(stream_v2.stream(ir, x, 2)[2], alone[0])

    def test_rejects_hop_not_multiple_of_stride(self):
        with self.assertRaises(ValueError):
            stream_v2.stream(tiny("flat"), [0] * 6, 3)


if __name__ == "__main__":
    unittest.main()
