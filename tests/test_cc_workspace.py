import copy
import unittest

from run_rtl import ROOT
from run_sdk_smoke import module_at


class FaultCCWorkspaceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.workspace = module_at("test_cc_workspace_impl", ROOT / "packages/fault-cc/workspace.py")

    def test_branch_inputs_remain_live_until_consumed(self):
        def instruction(inputs, output):
            return {"inputs": inputs, "output": output}

        ir = {"outputs": ["result", "early"],
              "tensors": {name: {"shape": [1, 8]} for name in ("early", "a", "b", "result", "discarded")},
              "nodes": [instruction(["x"], "early"), instruction(["early"], "a"),
                        instruction(["a"], "b"), instruction(["b"], "result"),
                        instruction(["x"], "discarded")]}
        _, _, sequential = self.workspace.allocate(ir, "sequential")
        _, _, reuse = self.workspace.allocate(ir, "reuse")
        self.assertEqual(sequential["peak_bytes"], 128)
        self.assertEqual(reuse["peak_bytes"], 96)
        self.assertEqual(reuse["tensors"]["a"]["offset"], reuse["tensors"]["result"]["offset"])
        self.assertNotIn("discarded", reuse["tensors"])
        self.assertEqual(reuse["tensors"]["early"]["last_use"], 4)
        with self.assertRaisesRegex(ValueError, "overlap"):
            overlapping = copy.deepcopy(reuse["tensors"])
            overlapping["result"]["offset"] = overlapping["early"]["offset"]
            self.workspace.validate(overlapping, reuse["peak_bytes"])
        with self.assertRaisesRegex(ValueError, "bounds"):
            unaligned = copy.deepcopy(reuse["tensors"])
            unaligned["result"]["offset"] += 1
            self.workspace.validate(unaligned, reuse["peak_bytes"])
