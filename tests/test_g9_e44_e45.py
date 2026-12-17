"""Parser tests for tests/audit_g9_e44_e45.py and the IR reader of tests/g9_gate_wsl.py (synthetic inputs only)."""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import audit_g9_e44_e45 as audit  # noqa: E402
import g9_gate_wsl  # noqa: E402

GRT = """[INFO GRT-0101] Running extra iterations to remove overflow.
Total          2704472       1077357           39.84%             9 /  7 / 6047
[INFO GRT-0197] Via related to pin nodes: 1
Total          2936264        844324           28.76%             0 /  0 /  0
"""
POWER = """unannotated   878
Sequential           1.0e-03 0.0e+00 0.0e+00 1.0e-03  10%
Combinational        1.0e-03 0.0e+00 0.0e+00 1.0e-03  10%
Clock                1.0e-03 0.0e+00 0.0e+00 1.0e-03  10%
Macro                7.0e-03 0.0e+00 0.0e+00 7.0e-03  70%
Pad                  0.0e+00 0.0e+00 0.0e+00 0.0e+00   0%
Total                1.0e-02 0.0e+00 0.0e+00 1.0e-02 100%
"""
LIB = """library(x){
    default_cell_leakage_power : 0.0 ;
    cell_leakage_power : 0.017726;
    pin(clk0){
        internal_power(){ when : "!csb0"; rise_power(scalar){ values("1.380840e+01"); } fall_power(scalar){ values("1.380840e+01"); } }
        internal_power(){ when : "csb0"; rise_power(scalar){ values("1.380840e+01"); } fall_power(scalar){ values("1.380840e+01"); } }
        timing(){ values("0.5"); }
    }
    pin(clk1){
        internal_power(){ when : "!csb1"; rise_power(scalar){ values("1.380840e+01"); } fall_power(scalar){ values("1.380840e+01"); } }
        timing(){ }
    }
}
"""


class ParserTests(unittest.TestCase):
    def test_overflow_takes_last_total_row(self):
        self.assertEqual(audit.overflow(GRT), 0)
        self.assertEqual(audit.overflow(GRT.split("[INFO GRT-0197]")[0]), 6047)
        with self.assertRaises(ValueError):
            audit.overflow("no route here")

    def test_power_groups(self):
        groups = audit.power_groups(POWER)
        self.assertEqual(groups["Macro"][3], 7.0e-03)
        self.assertEqual(groups["unannotated"], 878)

    def test_sram_energy_ignores_default_leakage_and_timing(self):
        energy, leakage = audit.sram_clock_energy(LIB)
        self.assertAlmostEqual(energy, 4 * 13.8084)
        self.assertEqual(leakage, 0.017726)
        # 25 MHz: 55.2336 pJ x 25e6 = 1.38084 mW internal per macro, as OpenSTA reports.
        self.assertAlmostEqual(energy * 1e-12 * 25e6 * 1e3, 1.38084)

    def test_state_dependent_sram_energy_is_refused(self):
        with self.assertRaises(ValueError):
            audit.sram_clock_energy(LIB.replace('when : "csb0"; rise_power(scalar){ values("1.380840e+01")',
                                                'when : "csb0"; rise_power(scalar){ values("2.0e+00")'))

    def test_claim_numbers(self):
        self.assertEqual(audit.numbers("utilization 0.78/0.75/0.72/0.69, overflow", "utilization"),
                         [0.78, 0.75, 0.72, 0.69])
        with self.assertRaises(ValueError):
            audit.numbers("nothing", "overflow")

    def test_ir_drop(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "v.csv"
            p.write_text("Instance,Terminal,Layer,X location,Y location,Voltage\n"
                         "a,VPWR,li1,1,1,1.800000\nb,VPWR,li1,1,1,1.799388\n")
            self.assertEqual(g9_gate_wsl.ir_drop_mv(p, "VPWR"), (0.612, 2))
            p.write_text("Instance,Terminal,Layer,X location,Y location,Voltage\na,VGND,li1,1,1,0.000490\n")
            self.assertEqual(g9_gate_wsl.ir_drop_mv(p, "VGND"), (0.49, 1))


if __name__ == "__main__":
    unittest.main()
