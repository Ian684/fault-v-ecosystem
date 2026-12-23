"""Negative controls for tests/audit_lab11_overhead.py. Run: python -I -B tests/test_lab11_overhead_audit.py"""
import copy
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import audit_lab11_overhead as a  # noqa: E402


@unittest.skipUnless(a.HW.is_dir() and a.DATA.is_dir(), "needs the hardware checkout and the raw G10b records")
class Lab11Audit(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.speech = a.load(*a.RUNS["speech"])
        cls.cell = next(c for c in cls.speech.values() if c["config"] == "B7")

    def problems(self, cell):
        out = []
        a.check_cell("x", cell, out)
        return out

    def test_clean(self):
        self.assertEqual(self.problems(copy.deepcopy(self.cell)), [])

    def test_missing_hop_entry(self):
        c = copy.deepcopy(self.cell)
        c["lab11"].pop()
        self.assertTrue(self.problems(c))

    def test_missing_l1_value(self):
        c = copy.deepcopy(self.cell)
        c["lab11"][5]["l1"].pop()
        self.assertTrue(self.problems(c))

    def test_missing_region(self):
        c = copy.deepcopy(self.cell)
        del c["lab11"][5]["bytes"]["scratch"]
        self.assertTrue(self.problems(c))

    def test_missing_stack(self):
        c = copy.deepcopy(self.cell)
        c["lab11"][5]["stack_peak_bytes"] = 0
        self.assertTrue(self.problems(c))

    def test_not_exact(self):
        c = copy.deepcopy(self.cell)
        c["exact"] = False
        self.assertTrue(self.problems(c))

    def test_tampered_raw_file(self):
        run, raw, n = a.RUNS["speech"]
        with tempfile.TemporaryDirectory() as tmp:
            for f in raw.glob("*.json"):
                shutil.copy(f, tmp)
            f = sorted(Path(tmp).glob("*.json"))[0]
            data = f.read_bytes()
            f.write_bytes(data[:-2] + bytes([data[-2] ^ 1]) + data[-1:])
            with self.assertRaises(ValueError):
                a.load(run, Path(tmp), n)

    def test_median_moves(self):
        c = copy.deepcopy(self.speech)
        for cell in c.values():
            for e in cell["lab11"]:
                e["bytes"]["dmem"]["read"] += 4
        self.assertNotEqual(a.medians(c, lambda x: x["config"])["B7"]["dmem"],
                            a.medians(self.speech, lambda x: x["config"])["B7"]["dmem"])


if __name__ == "__main__":
    unittest.main()
