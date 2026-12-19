"""Target selection for the 2.0 RTL runners (ADR 0041/0042): per-target RTL lists, inherited sections, patches."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import v2_target  # noqa: E402


class V2TargetSelectTests(unittest.TestCase):
    def test_each_target_checks_its_own_soc_files(self):
        for target in (v2_target.DEFAULT, v2_target.SECOND):
            entry, manifest, status, inherited = v2_target.load(target, None)
            paths = v2_target.rtl_paths(manifest, target)
            self.assertEqual(paths[:2], v2_target.RTL_ORDER)
            self.assertEqual(entry["id"], target)
        _, h2t, _, _ = v2_target.load(v2_target.SECOND, None)
        # The default's SoC list does not satisfy the second target, and the reverse.
        with self.assertRaisesRegex(ValueError, "expected fv2-pynq-k4_75 SoC files"):
            v2_target.rtl_paths(h2t, v2_target.DEFAULT)
        _, k4, _, _ = v2_target.load(v2_target.DEFAULT, None)
        with self.assertRaisesRegex(ValueError, "expected fv2-pynq-h2t-k4_62 SoC files"):
            v2_target.rtl_paths(k4, v2_target.SECOND)

    def test_inherited_sections_only_for_second_target(self):
        _, _, _, inherited = v2_target.load(v2_target.DEFAULT, None)
        self.assertEqual(inherited, [])
        _, manifest, status, inherited = v2_target.load(v2_target.SECOND, None)
        self.assertEqual(sorted(inherited), ["counters", "stream"])
        self.assertEqual(status["status"], "ACTIVE")  # ADR 0045
        self.assertIn("output_record", manifest["stream"])

    def test_verilator_patch(self):
        soc = b"input logic sin_valid = 1'b0, input logic [31:0] sin_data = 32'd0,\n    input  logic uart_rx = 1'b1,"
        self.assertEqual(v2_target.verilator_patch("v2/rtl/soc/fv2_soc.sv", soc, v2_target.DEFAULT),
                         b"input logic sin_valid, input logic [31:0] sin_data,\n    input  logic uart_rx = 1'b1,")
        self.assertTrue(v2_target.verilator_patch("v2/rtl/h2t/fv2_soc.sv", soc, v2_target.SECOND)
                        .endswith(b"input  logic uart_rx,"))
        impl = b"u0(.gpio_in(2'b0), .x); u1(.gpio_in(2'b0), .y);"
        self.assertEqual(v2_target.verilator_patch("v2/rtl/board/fv2_board_impl.sv", impl, v2_target.DEFAULT), impl)
        self.assertEqual(v2_target.verilator_patch("v2/rtl/board/fv2_board_impl.sv", impl, v2_target.SECOND).count(
            b".uart_rx(1'b1)"), 2)
        with self.assertRaisesRegex(ValueError, "two SoC instances"):
            v2_target.verilator_patch("v2/rtl/board/fv2_board_impl.sv", b"u0(.gpio_in(2'b0),", v2_target.SECOND)


if __name__ == "__main__":
    unittest.main()
