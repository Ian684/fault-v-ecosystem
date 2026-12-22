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
        for length, offered in ((4096, True), (4100, False)):                   # the engines take 1,024 words
            self.assertEqual("dma_candidate" in self.planner.select(*asic, "dot", [length]), offered)
        self.assertNotIn("dma_candidate", self.planner.select(*asic, "dense", [16, 4]))


class KernelShapeTests(unittest.TestCase):
    """The planner alone, on a small made-up receipt."""

    PROFILE = {"id": "fv1-asic-core", "hardware_commit": "h", "isa": {"custom": [{"name": "DOT4"}, {"name": "RQNT8"}]}}
    LOCK = {"contract_sha256": "c"}

    @classmethod
    def setUpClass(cls):
        cls.planner = KernelPlanTests.setUpClass() or KernelPlanTests.planner

    def select(self, scalar=20, packed=10, profile=None, rows=1, **changes):
        row = {"shape": ["DENSE", 8, 1, 8, 4, 1, False], "scalar_cycles": scalar, "packed_cycles": packed}
        receipt = {"hardware_commit": "h", "contract_sha256": "c", "exit": 0, "cycle_rows": [row] * rows, **changes}
        return self.planner.select({**self.PROFILE, **(profile or {})}, self.LOCK, "dense", [8, 4], receipt)

    def test_keys(self):
        for operator, shape, key in (("dot", [16], ["DOT", 16, 1, 16, 1, 1, False]), ("dense", [8, 4], ["DENSE", 8, 1, 8, 4, 1, False]),
                                     ("conv", [10, 2, 3, 4, 2, 1], ["CONV", 10, 2, 3, 4, 2, True]),
                                     ("conv", [3, 2, 3, 4, 1, 0], ["CONV", 3, 2, 3, 4, 1, False]),
                                     ("conv", [2, 2, 3, 4, 1, 1], ["CONV", 2, 2, 3, 4, 1, True])):
            self.assertEqual(self.planner.measurement_key(operator, shape), key)

    def test_wrong_shapes(self):
        for operator, shape, message in (
                ("pool", [16], "operator or shape rank"), ("dot", [16, 1], "operator or shape rank"), ("dense", [16], "operator or shape rank"),
                ("conv", [10, 2, 3, 4, 2], "operator or shape rank"), ("dot", [0], "dimensions"), ("dot", [16385], "dimensions"),
                ("dot", [True], "dimensions"), ("dense", [8, 4.0], "dimensions"), ("conv", [10, 2, 3, 4, 0, 1], "dimensions"),
                ("conv", [10, 2, 3, 4, 2, 2], "padding"), ("conv", [10, 2, 3, 4, 2, True], "padding"), ("conv", [2, 2, 3, 4, 1, 0], "padding")):
            with self.subTest(operator=operator, shape=shape), self.assertRaisesRegex(ValueError, message):
                self.planner.measurement_key(operator, shape)

    def test_memory_budget(self):
        # 15 KiB for operands, bias and output: 2n + 4, n + nf + 5f, and fc + kcf + f(4 + frames out).
        for operator, fits, too_big in (("dot", [7678], [7679]), ("dense", [1, 2559], [1, 2560]),
                                        ("conv", [100, 1, 100, 100, 1, 0], [100, 1, 100, 100, 1, 1]),
                                        ("conv", [100, 1, 100, 74, 1, 1], [100, 1, 100, 75, 1, 1])):
            self.planner.measurement_key(operator, fits)
            with self.subTest(operator=operator), self.assertRaisesRegex(ValueError, "DMEM budget"):
                self.planner.measurement_key(operator, too_big)

    def test_the_faster_backend_that_the_target_has(self):
        for plan, backend, flags in ((self.select(), "packed", ["-DFAULT_NN_V1_PACKED"]), (self.select(packed=20), "scalar", []),
                                     (self.select(profile={"isa": {"custom": [{"name": "DOT4"}]}}), "scalar", [])):
            self.assertEqual((plan["backend"], plan["cflags"], plan["reason"]), (backend, flags, "Exact-shape ASIC RTL measurement"))
        for unmeasured in (self.select(hardware_commit="x"), self.select(contract_sha256="x"), self.select(rows=0)):
            self.assertEqual((unmeasured["backend"], unmeasured["cycles"]), ("scalar", None))

    def test_receipts_that_cannot_decide(self):
        for value in (1, False, "0", None):
            with self.subTest(exit=value), self.assertRaisesRegex(ValueError, "did not pass"):
                self.select(exit=value)
        with self.assertRaisesRegex(ValueError, "ambiguous"):
            self.select(rows=2)
        for cycles in ({"scalar": 0}, {"packed": -1}, {"scalar": 20.5}, {"packed": True}):
            with self.subTest(cycles), self.assertRaisesRegex(ValueError, "invalid measured cycle count"):
                self.select(**cycles)
