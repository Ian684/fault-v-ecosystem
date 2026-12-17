"""Parsers of the G9 E43 EM recomputation (tests/g9_gate_wsl.py) on synthetic inputs; no WSL needed."""
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import g9_gate_wsl as g  # noqa: E402

LEF = """LAYER via
  TYPE CUT ;
  DCCURRENTDENSITY AVERAGE 0.29 ; # mA per via
END via
LAYER met1
  TYPE ROUTING ;
  DCCURRENTDENSITY AVERAGE 2.8 ; # mA/um
END met1
LAYER met2
  DCCURRENTDENSITY AVERAGE 2.8 ;
END met2
"""
DEF = """UNITS DISTANCE MICRONS 1000 ;
SPECIALNETS 2 ;
- VPWR ( * VPWR ) + USE POWER
  + ROUTED met1 480 + SHAPE FOLLOWPIN ( 0 0 ) ( 100 0 )
    NEW met2 0 ( 1 1 ) via_1
    NEW met2 370 + SHAPE STRIPE ( 0 0 ) ( 0 10 )
    NEW met1 600 + SHAPE STRIPE ( 0 0 ) ( 0 10 ) ;
- VGND ( * VGND ) + USE GROUND
  + ROUTED met1 480 ( 0 0 ) ( 1 0 ) ;
END SPECIALNETS
"""
RPT = "Node0 Layer,Node0 X location,Node0 Y location,Node1 Layer,Node1 X location,Node1 Y location,Current\n"


class ParserTests(unittest.TestCase):
    def test_lef_limits(self):
        self.assertEqual(g.lef_limits(LEF), {"via": 0.29, "met1": 2.8, "met2": 2.8})

    def test_def_widths_skip_vias_and_take_minimum(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "t.def"
            p.write_text(DEF)
            self.assertEqual(g.def_strap_widths(p), {"VPWR/met1": 0.48, "VPWR/met2": 0.37, "VGND/met1": 0.48})

    def test_screen_ratios_and_injection(self):
        limits = {"via": 0.29, "met1": 2.8, "met2": 2.8}
        widths = {"VPWR/met1": 0.5, "VPWR/met2": 0.5}
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "em-VPWR.rpt"
            p.write_text(RPT + "met1,0,0,met1,1,0,7.0e-04\nmet2,0,0,met1,0,0,1.45e-04\n")
            worst, rows = g.em_screen(p, "VPWR", limits, widths)
            self.assertEqual(rows, 2)
            self.assertAlmostEqual(worst["met1"]["ratio"], 0.5)          # 0.7 mA / (2.8 mA/um * 0.5 um)
            self.assertAlmostEqual(worst["met1->met2"]["ratio"], 0.5)    # 0.145 mA / 0.29 mA, order-independent
            worst, _ = g.em_screen(p, "VPWR", limits, widths, inject=0.30)
            self.assertGreater(worst["met1->met2"]["ratio"], 1.0)

    def test_bad_header_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "em-VPWR.rpt"
            p.write_text("a,b\n")
            with self.assertRaises(ValueError):
                g.em_screen(p, "VPWR", {}, {})


if __name__ == "__main__":
    unittest.main()
