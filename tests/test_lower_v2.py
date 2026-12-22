import importlib.util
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
        model["convs"][0]["weights"] = [[10, 20, 11, 21]] * 4            # tap-major: (t0,c0),(t0,c1),(t1,c0),(t1,c1)
        self.assertEqual(lower_v2.lower(model)["convs"][0]["weight"], [[[10, 11], [20, 21]]] * 4)

    def test_frame_bytes_fit_sequencer_field(self):
        lower_v2._check_frame_bytes(255)
        model = ir()
        layer = model["convs"][0]
        for channels in (252, 255, 256):
            with self.subTest(channels=channels):
                layer.update(channels=channels, weights=[[1] * 8] * channels, bias=[0] * channels)
                model["fc1"]["weights"] = [[1] * channels] * 4
                if channels == 252:
                    self.assertEqual(lower_v2.lower(model)["arch"]["convs"][0]["cout"], 252)
                else:
                    reason = "ALIGN" if channels == 255 else "frame bytes"
                    with self.assertRaisesRegex(ValueError, f"^REJECTED: .*{reason}"):
                        lower_v2.lower(model)

    def test_conv_stride_fits_sequencer_field(self):
        model = ir()
        layer = dict(model["convs"][0], input_channels=4, taps=256, stride=255, weights=[[1] * 1024] * 4)
        model["convs"].append(layer)
        self.assertEqual(lower_v2.lower(model)["arch"]["convs"][1]["s"], 255)
        layer["stride"] = 256
        with self.assertRaisesRegex(ValueError, "^REJECTED: .*stride"):
            lower_v2.lower(model)

    def test_flat_hop_per_stride_fits_sequencer_field(self):
        model = ir("flat")
        model.update(input_window=1024, frames=256)
        model["fc1"]["weights"] = [[1] * 1024] * 4
        self.assertEqual(lower_v2.variant(model, "state", 4 * 255, 1), ("", None, [(0, 1020)]))
        with self.assertRaisesRegex(ValueError, "^REJECTED: .*hop/S"):
            lower_v2.variant(model, "state", 4 * 256, 1)
        self.assertEqual(lower_v2.variant(ir(), "state", 4 * 256, 1), ("", None, [(0, 1024)]))

    def test_conv_ring_offsets_are_word_aligned(self):
        model = ir()
        layer = model["convs"][0]
        self.assertEqual(lower_v2.lower(model)["arch"]["convs"][0]["s"], 4)
        for taps, stride in ((8, 5), (7, 4), (2, 2)):
            with self.subTest(taps=taps, stride=stride):
                layer.update(taps=taps, stride=stride, weights=[[1] * taps] * 4)
                with self.assertRaisesRegex(ValueError, "^REJECTED: .*ALIGN"):
                    lower_v2.lower(model)

    def test_head_kind_follows_ir(self):
        self.assertEqual(lower_v2.lower(ir("gap"))["fc1"]["input"], "frame_sum")
        self.assertEqual(lower_v2.lower(ir("flat"))["fc1"]["input"], "frames")

    def test_variants_and_host_feed(self):
        self.assertEqual(lower_v2.variant(ir(), "state", 8, 3), ("", None, [(0, 24)]))
        self.assertEqual(lower_v2.variant(ir(), "fast_gap", 8, 3), ("-DFAST_GAP", None, [(0, 24)]))
        self.assertEqual(lower_v2.variant(ir(), "epoch", 8, 4)[:2], ("-DEPOCH_AT=3", 3))
        flags, _, ranges = lower_v2.variant(ir(), "dense", 8, 3)
        self.assertEqual(flags, f"-DB6_DENSE -DB6_NCH={lower_v2.dense_chunks(ir())}")
        self.assertEqual(ranges[0], (0, 8))

    def test_a_stream_that_must_be_restarted(self):
        # The firmware counts samples in 32 bits; only software state with a power of two as stride survives the wrap.
        for stride, kind, limit in ((4, "state", None), (6, "state", 1 << 32), (4, "fast_gap", 1 << 32), (4, "dense", 1 << 32)):
            self.assertEqual(lower_v2.restart_before({"stride": stride}, kind), limit)

    def test_refusals(self):
        for kind, reason in (("cert", "SEQ_CERT=0"), ("b7", "software state"), ("joint", "UNSUPPORTED: firmware variant joint")):
            with self.assertRaisesRegex(ValueError, reason):
                lower_v2.variant(ir(), kind, 8, 3)
        with self.assertRaises(ValueError):
            lower_v2.variant(ir("flat"), "fast_gap", 8, 3)
        for hop in (6, 0, -4):
            with self.assertRaisesRegex(ValueError, "positive multiple"):
                lower_v2.variant(ir(), "state", hop, 3)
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
            original, lower_v2.BOUND_SETS = lower_v2.BOUND_SETS, (copy, *lower_v2.BOUND_SETS[1:])
            try:
                with self.assertRaisesRegex(ValueError, "ABI_MISMATCH"):
                    lower_v2.bound_tools(MANIFEST)
            finally:
                lower_v2.BOUND_SETS = original

    @unittest.skipUnless(importlib.util.find_spec("numpy"), "fv2c needs numpy")
    def test_h2t_scratch_boundary_and_packed_fields(self):
        from v2_bound_h2t import fv2c
        layout = fv2c.Layout(0)
        layout.alloc("last", 1024)
        layout.place()
        self.assertEqual(layout.addr["last"], 4096)
        overflow = fv2c.Layout(0)
        overflow.alloc("crosses", 1025)
        with self.assertRaisesRegex(fv2c.CompileError, "over capacity"):
            overflow.place()
        # One convolution, FC1 and FC2. Each requires f0..f7.
        info, _ = fv2c.compile_model(lower_v2.lower(ir("flat")), 4)
        self.assertEqual([a for a, _ in info["cfg"] if a >= 0x40], list(range(0x40, 0x58)))

    def test_bound_tools_pick_the_set_of_each_target(self):
        # ADR 0042: the second target binds a different fv2c.py, so its own vendored set is chosen.
        h2t = json.loads((ROOT / "contracts/fv2-pynq-h2t-k4_62.target.json").read_text(encoding="utf-8"))
        self.assertEqual(lower_v2.bound_tools(MANIFEST)[0].parent.name, "v2_bound")
        self.assertEqual(lower_v2.bound_tools(h2t)[0].parent.name, "v2_bound_h2t")
        other = json.loads(json.dumps(h2t))
        other["bound_files"]["compiler"]["v2/tools/fv2c.py"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "no vendored"):
            lower_v2.bound_tools(other)


if __name__ == "__main__":
    unittest.main()
