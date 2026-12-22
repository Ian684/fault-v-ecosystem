"""The shared paired statistics must reproduce the archived audit receipts from their archived raw records.

Those receipts were written before the functions were shared, and their numbers agreed with the hardware summaries, so
they are an outside reference for packages/fault-lab/paired_stats.py.
"""
import importlib.util
import json
import os
from pathlib import Path
import sys
import tarfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "tests"), str(ROOT / "packages/fault-lab")]
EVIDENCE = Path(os.environ.get("FV_EVIDENCE", ROOT / "evidence"))
G10 = EVIDENCE / "k5-g10-audit-20261212T062506Z-794d17ec"
G10B = EVIDENCE / "k5-g10b-audit-20261221T111136Z-1d95988b"


def records(folder):
    with tarfile.open(folder / "records.tar.gz") as tar:
        return {Path(m.name).name: json.load(tar.extractfile(m)) for m in tar if m.isfile()}


@unittest.skipUnless(importlib.util.find_spec("numpy"), "numpy required")
class PairedStats(unittest.TestCase):
    def test_warm_median(self):
        from paired_stats import unit_median
        self.assertEqual(unit_median([99, 99, 99, 5, 7, 9]), 7)
        with self.assertRaisesRegex(ValueError, "no warm"):
            unit_median([1, 2, 3])

    @unittest.skipUnless(G10.is_dir(), "archived evidence required")
    def test_g10_receipt_is_reproduced(self):
        import run_g10_audit as audit
        import statistics
        raw, archived = records(G10), json.loads((G10 / "pairs.json").read_bytes())
        self.assertTrue(archived)
        for pair in archived:
            with self.subTest(pair=pair["key"]):
                units, ratios = audit.paired(raw, *pair["key"])
                self.assertEqual((len(units), len(ratios)), (pair["n_units"], pair["n_ok"]))
                if ratios:
                    self.assertEqual(statistics.median(ratios.values()), pair["median"])
                    self.assertEqual(audit.bootstrap(list(ratios.values())), pair["ci95"])

    @unittest.skipUnless(G10B.is_dir(), "archived evidence required")
    def test_g10b_receipt_is_reproduced(self):
        import run_g10b_audit as audit
        raw, archived = list(records(G10B).values()), json.loads((G10B / "receipt.json").read_bytes())["pairs"]
        self.assertTrue(archived)
        for pair in archived:
            with self.subTest(pair=pair["key"]):
                own = audit.paired(raw, *pair["key"][:4])
                self.assertEqual({k: own[k] for k in pair}, pair)


if __name__ == "__main__":
    unittest.main()
