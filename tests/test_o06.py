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
                self.assertEqual(plan["ring_offsets"], ir["lowering"]["ring_offsets"])
                scratch = 368 if name.startswith("kws") else 120
                self.assertEqual(plan["workspace_bytes"], scratch)
                self.assertEqual(plan["activation_buffer_bytes"], scratch + 64 + 16)
                with self.assertRaisesRegex(ValueError, "scratch"):
                    self.cc.check_target_memory(plan, scratch - 1, 65536)

    def test_unequal_hidden_and_channel_widths(self):
        for name, partial in (("pu3_gap", 64), ("pu3_flat", 12)):
            ir = self.ir(name)
            for field in ("weights", "bias"):
                ir["fc1"][field] = ir["fc1"][field][:3]
            ir["fc2"]["weights"] = [row[:3] for row in ir["fc2"]["weights"]]
            _, plan = self.cc.lower(ir, stream_head=True)
            self.assertEqual(plan["partial_bytes"], partial)
            self.assertEqual(plan["activation_buffer_bytes"], 120 + partial + 3)
