import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "packages/fault-cc"))
import lower_v2  # noqa: E402

MANIFEST = json.loads((ROOT / "contracts/fv2-pynq-k4_75.target.json").read_text(encoding="utf-8"))


def ir(head="gap"):
    conv = {"taps": 8, "stride": 4, "input_channels": 1, "channels": 4, "weights": [[1] * 8] * 4, "bias": [0] * 4,
            "multiplier": 1, "shift": 1}
    return {"stride": 4, "frames": 4, "head": head, "input_window": 16, "classes": ["a", "b"], "convs": [conv],
            "fc1": {"weights": [[1] * (4 if head == "gap" else 16)] * 4, "bias": [0] * 4, "multiplier": 1, "shift": 1},
            "fc2": {"weights": [[1] * 4] * 2, "bias": [0, 0]}}


class LowerV2Test(unittest.TestCase):
    def test_conv_weights_become_cout_cin_k_with_tap_zero_newest(self):
        model = ir()
        model["convs"][0]["input_channels"], model["convs"][0]["taps"] = 2, 2
        model["convs"][0]["weights"] = [[10, 20, 11, 21]]                # tap-major: (t0,c0),(t0,c1),(t1,c0),(t1,c1)
        model["convs"][0]["channels"] = 1
        self.assertEqual(lower_v2.lower(model)["convs"][0]["weight"], [[[10, 11], [20, 21]]])

    def test_head_kind_follows_ir(self):
        self.assertEqual(lower_v2.lower(ir("gap"))["fc1"]["input"], "frame_sum")
        self.assertEqual(lower_v2.lower(ir("flat"))["fc1"]["input"], "frames")

    def test_variants_and_host_feed(self):
        self.assertEqual(lower_v2.variant(ir(), "state", 8, 3), ("", None, [(0, 24)]))
        self.assertEqual(lower_v2.variant(ir(), "epoch", 8, 4)[:2], ("-DEPOCH_AT=3", 3))
        flags, _, ranges = lower_v2.variant(ir(), "dense", 8, 3)
        self.assertEqual(flags, f"-DB6_DENSE -DB6_NCH={lower_v2.dense_chunks(ir())}")
        self.assertEqual(ranges[0], (0, 8))

    def test_refusals(self):
        for kind in ("cert", "b7", "joint"):
            with self.assertRaises(ValueError):
                lower_v2.variant(ir(), kind, 8, 3)
        with self.assertRaises(ValueError):
            lower_v2.variant(ir("flat"), "fast_gap", 8, 3)
        with self.assertRaises(ValueError):
            lower_v2.variant(ir(), "state", 6, 3)
        with self.assertRaises(ValueError):
            lower_v2.variant(ir(), "epoch", 8, 3, epoch_at=3)

    def test_locked_params_have_certificates_disabled(self):
        params = int(MANIFEST["board"]["expected_registers"]["PARAMS"], 16)
        self.assertEqual(params >> 11 & 1, 0)                            # SEQ_CERT (fv2_board_impl PARAMS layout)
        self.assertEqual(params >> 12 & 1, 1)                            # CPU_REQ_REG
        self.assertEqual(params >> 31, 1)                                # CPU_REQ_DEC

    def test_bound_tools_match_manifest_and_tamper_is_refused(self):
        compiler, build = lower_v2.bound_tools(MANIFEST)
        self.assertTrue(compiler.is_file() and build.is_file())
        with tempfile.TemporaryDirectory() as folder:
            copy = Path(folder) / "v2_bound"
            shutil.copytree(lower_v2.BOUND, copy)
            (copy / "fw2/fv2_main.c").write_bytes((copy / "fw2/fv2_main.c").read_bytes() + b"\n")
            original, lower_v2.BOUND = lower_v2.BOUND, copy
            try:
                with self.assertRaises(ValueError):
                    lower_v2.bound_tools(MANIFEST)
            finally:
                lower_v2.BOUND = original


if __name__ == "__main__":
    unittest.main()
