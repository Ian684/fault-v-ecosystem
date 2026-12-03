import unittest
from run_sdk_smoke import ROOT, module_at

b4 = module_at("b4_audit_test", ROOT/"packages/fault-lab/audit_b4.py")
TRACE = """WIN 0 cycles=100 at=100
WIN 1 cycles=30 at=130
WIN 2 cycles=34 at=164
HALT trap=1 status=1 cycles=169 bad_access=0
OUT 0 4
OUT 1 1
OUT 2 4
DONE
"""
SUMMARY = {"windows":3, "got":[4,1,4], "expected":[4,1,4], "per_window_cycles":[100,30,34],
           "steady_median_cycles":32,"total_cycles":169,"bad_access":0,"class_agreement":3,
           "verdict":"PASS","hop":128,"model":"pilot.json"}


class AuditB4Tests(unittest.TestCase):
    def test_cold_excluded(self):
        self.assertEqual(b4.audit(TRACE, SUMMARY)["steady_median_cycles"],32)

    def test_corrupted_traces(self):
        edits = (("OUT 1 1","OUT 1 0"),("OUT 1 1","OUT 1 1\nOUT 1 1"),
                 ("at=164","at=163"),("bad_access=0","bad_access=1"),("DONE",""))
        for old, new in edits:
            with self.subTest(old=old,new=new), self.assertRaises(ValueError):
                b4.audit(TRACE.replace(old,new),SUMMARY)
