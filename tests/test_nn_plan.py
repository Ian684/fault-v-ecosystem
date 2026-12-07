import importlib.util
import json
import unittest

from fv import ROOT, load_profile


class KernelPlanTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        spec = importlib.util.spec_from_file_location("fault_nn_plan", ROOT / "packages/fault-nn/kernel_plan.py")
        cls.planner = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.planner)
        path = ROOT / "evidence/k2-nn-bench-20261203T113416Z-fad63f61/receipt.json"
        cls.receipt = json.loads(path.read_bytes())

    def test_exact_rtl_measurements_select_faster_backend(self):
        profile, lock = load_profile("fv1-asic-core")
        for shape, expected in (([3], "scalar"), ([16], "packed")):
            plan = self.planner.select(profile, lock, "dot", shape, self.receipt)
            self.assertEqual(plan["backend"], expected)
            self.assertEqual(plan["cycles"][expected], min(plan["cycles"].values()))

    def test_unmeasured_shape_and_target_use_scalar(self):
        asic = load_profile("fv1-asic-core")
        fpga = load_profile("fv1-fpga-demo")
        for profile_lock, shape in ((asic, [17]), (fpga, [16])):
            plan = self.planner.select(*profile_lock, "dot", shape, self.receipt)
            self.assertEqual(plan["backend"], "scalar")
            self.assertIsNone(plan["cycles"])

    def test_invalid_shape_and_failed_receipt_reject(self):
        profile, lock = load_profile("fv1-asic-core")
        with self.assertRaises(ValueError):
            self.planner.select(profile, lock, "conv", [2, 4, 3, 2, 1, 0], self.receipt)
        with self.assertRaises(ValueError):
            self.planner.select(profile, lock, "dense", [12000, 12000], self.receipt)
        with self.assertRaises(ValueError):
            self.planner.select(profile, lock, "dot", [16], {**self.receipt, "exit": 1})

    def test_unmeasured_dma_remains_opt_in_for_legal_word_aligned_shape(self):
        asic = load_profile("fv1-asic-core")
        fpga = load_profile("fv1-fpga-demo")
        selected = self.planner.select(*asic, "dot", [16], self.receipt)
        self.assertEqual(selected["backend"], "packed")
        self.assertEqual(selected["dma_candidate"]["workspace_bytes"], 16)
        self.assertFalse(selected["dma_candidate"]["auto_select"])
        self.assertIsNone(selected["dma_candidate"]["measured_cycles"])
        self.assertNotIn("dma_candidate", self.planner.select(*asic, "dot", [17]))
        self.assertNotIn("dma_candidate", self.planner.select(*fpga, "dot", [16]))
