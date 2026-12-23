"""The parts of the final H2C audit that need no big file. The audit itself runs its other controls on the real netlists and layouts."""
import importlib.util
from pathlib import Path
import subprocess
import sys
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
HAS_NUMPY, HAS_TCL = (importlib.util.find_spec(name) is not None for name in ("numpy", "tkinter"))
if HAS_NUMPY:
    import audit_h2c_wrapper as audit


def has_receipts():
    if not HAS_NUMPY or not Path(audit.core.HARDWARE).is_dir():
        return False
    call = ["git", "-C", audit.core.HARDWARE, "cat-file", "-e", f"{audit.PIN}:{audit.RUNS}{audit.SIGNOFF}/meta.json"]
    return subprocess.run(call, capture_output=True).returncode == 0


@unittest.skipUnless(has_receipts(), "needs numpy and the hardware repository")
class Receipts(unittest.TestCase):
    def test_every_changed_receipt_is_refused(self):
        self.enterContext(mock.patch.object(audit.g9, "P", audit.PROFILE))
        names = {"manifest", "reports", "corners", "fill", "pads", "delays", *(["layout"] if HAS_TCL else [])}      # `layout` reads the clock from the SDC file
        runs, checks = audit.receipts(), audit.checks(lambda: dict(with_delays=99_234), None, None)
        for name in names:
            checks[name](runs)
        cases = [case for case in audit.CONTROLS if case[0] in names]
        self.assertEqual(len(audit.core.controls(runs, checks, cases)), len(cases))
        self.assertGreater(len(cases), 15)


@unittest.skipUnless(HAS_NUMPY and HAS_TCL, "needs numpy and Tcl")
class Constraints(unittest.TestCase):
    def test_two_ways_to_say_the_same(self):
        plain = """
            create_clock [get_ports clk_i] -name clk -period 40
            set_input_delay -max 3.17 -clock [get_clocks {clk}] [get_ports {sel_i[*]}]
            set_input_delay -min 1.19 -clock [get_clocks {clk}] [get_ports {sel_i[*]}]
            set_input_transition 0.6 [get_ports a]
            puts "\\[INFO\\]: done"
        """
        compact = """
            if {[info exists ::env(PERIOD)]} {create_clock -period [expr {$::env(PERIOD) * 1.0}] -name clk [get_ports clk_i]}
            foreach {port max min} {sel_i[*] 3.17 1.19} {
                set_input_delay -clock clk -max $max [get_ports $port]
                set_input_delay -clock clk -min $min [get_ports $port]
            }
            set_input_transition -max 0.6 [get_ports a]
            set_input_transition -min 0.6 [get_ports a]
        """
        self.assertEqual(audit.constraints(plain), audit.constraints(compact, PERIOD=40))
        for old, new in (("3.17", "3.18"), ("-max 3.17", "3.17"), ("sel_i[*]", "sel_i[0]"), ("-name clk", "-name clk2"), ("get_clocks {clk}", "get_clocks {b}")):
            with self.subTest(new=new):
                self.assertNotEqual(audit.constraints(plain), audit.constraints(plain.replace(old, new)))
        self.assertNotEqual(audit.constraints(compact, PERIOD=40), audit.constraints(compact, PERIOD=41))
        self.assertEqual(audit.constraints("set_load 1 [get_ports io_in[*]]"), audit.constraints("set_load 1 [get_ports {io_in[*]}]"))

    def test_an_unknown_command_is_refused(self):
        for text in ("exec whoami", "open x w", "file delete x", "source x", "socket a 1", "load x", "set_false_path -from a", "[abc]", "set_load $x"):
            with self.subTest(text=text), self.assertRaisesRegex(ValueError, "^SDC: "):
                audit.constraints(text)


if __name__ == "__main__":
    unittest.main()
