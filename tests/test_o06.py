"""No hardware checkout or tune cache needed for lowering regressions."""
from hashlib import sha256
import json
import unittest

from run_rtl import ROOT
from run_sdk_smoke import module_at


class StreamHeadTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cc = module_at("o06_native", ROOT / "packages/fault-cc/native.py")
        cls.archive = ROOT / "evidence/k3-cc-native-20261204T124202Z-0487f51e"
        cls.models = json.loads((cls.archive / "receipt.json").read_bytes())["models"]

    def ir(self, name):
        return json.loads((self.archive / name / "lower.stdout").read_bytes())

    def test_default_source_identity(self):
        for name, record in self.models.items():
            with self.subTest(model=name):
                ir = self.ir(name)
                self.cc.lower(ir, stream_head=True)
                code, plan = self.cc.lower(ir)
                self.assertEqual(sha256(code.encode("ascii")).hexdigest(), record["source_sha256"])
                self.assertNotIn("stream_head", plan)

    def test_one_frame_and_unchanged_histories(self):
        for name in self.models:
            with self.subTest(model=name):
                ir = self.ir(name)
                code, plan = self.cc.lower(ir, stream_head=True)
                self.assertNotIn("@HEAD@", code)
                self.assertNotIn("@INIT@", code)
                self.assertIn("partial[k] = 0", code)
                self.assertIn((ROOT / "packages/fault-cc/native_stream.c").read_text(encoding="ascii"), code)
                # GCC turns "partial[...] = {0}" into a memset call, which freestanding firmware cannot link.
                self.assertNotRegex(code, r"\bpartial\[[^\]]*\] = \{0\}")
                self.assertEqual(plan["ring_offsets"], ir["lowering"]["ring_offsets"])
                scratch = 368 if name.startswith("kws") else 120
                self.assertEqual(plan["workspace_bytes"], scratch)
                self.assertEqual(plan["activation_buffer_bytes"], scratch + 64 + 16)
                with self.assertRaisesRegex(ValueError, "scratch"):
                    self.cc.check_target_memory(plan, scratch - 1, 65536)

    def test_gpio_streaming_preserves_parameter_bytes_and_fits_v1(self):
        for name in self.models:
            with self.subTest(model=name):
                ir = self.ir(name)
                _, default, baseline = self.cc.lower_external(ir, 4096)
                code, plan, payload = self.cc.lower_external(ir, 4096, stream_head=True)
                self.assertNotIn("stream_head", default)
                self.assertTrue(plan["stream_head"])
                self.assertEqual(payload, baseline)
                self.assertIn("fv_native_run_stream", code)
                self.assertEqual(plan["workspace_bytes"], 368 if name.startswith("kws") else 120)
                self.assertTrue(self.cc.check_target_memory(plan, 4096, 16384)["minimum_fits"])

    def test_unequal_hidden_and_channel_widths(self):
        for name, partial in (("pu3_gap", 64), ("pu3_flat", 12)):
            ir = self.ir(name)
            for field in ("weights", "bias"):
                ir["fc1"][field] = ir["fc1"][field][:3]
            ir["fc2"]["weights"] = [row[:3] for row in ir["fc2"]["weights"]]
            _, plan = self.cc.lower(ir, stream_head=True)
            self.assertEqual(plan["partial_bytes"], partial)
            self.assertEqual(plan["activation_buffer_bytes"], 120 + partial + 3)
