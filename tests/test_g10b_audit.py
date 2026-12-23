"""Synthetic checks of the G10b recompute (tests/run_g10b_audit.py): rules, ratios and rejection of bad records."""
import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

try:
    import numpy  # noqa: F401
except ModuleNotFoundError:
    raise unittest.SkipTest("numpy is not installed in this interpreter") from None

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_g10b_audit as audit  # noqa: E402

UNITS = [str(u) for u in range(1, 31)]


def cell(config, unit, l2, hop=32, model="ecg5_flat"):
    return {"config": config, "model": model, "hop": hop, "unit": unit, "status": "OK", "exact": True,
            "hops_checked": len(l2), "hops_ok": len(l2), "l2": list(l2), "stream_sha256": f"s{unit}"}


def fixture(b6=10000, b7=900, b10=1000):
    records = []
    for i, u in enumerate(UNITS):
        warm = [0, 0, 0]
        records += [cell("B6", u, warm + [b6 + i] * 5), cell("B7", u, warm + [b7] * 5),
                    cell("B10", u, warm + [b10] * 5)]
    pairs = []
    for base in ("B6", "B7"):
        own = audit.paired(records, base, "B10", "ecg5_flat", 32)
        pairs.append({"base": base, "cand": "B10", "model": "ecg5_flat", "hop": 32, "n_units": 30, "n_ok": 30,
                      "median": own["median"], "ci95": own["ci95"]})
    summary = {"pairs": pairs, "rows": {"G10b-R": {"verdict": "SUPPORTED"}, "G10b-J": {"verdict": "NOT_SUPPORTED"}}}
    return records, summary


class Rules(unittest.TestCase):
    def test_clean_fixture_passes(self):
        records, summary = fixture()
        problems, fields = audit.check(records, set(UNITS), summary)
        self.assertEqual(problems, [])
        self.assertEqual(fields["verdicts"], {"G10b-R": "SUPPORTED", "G10b-J": "NOT_SUPPORTED"})

    def test_warm_hops_only(self):
        record = cell("B10", "1", [99999, 99999, 99999, 5, 7, 9])
        self.assertEqual(audit.unit_median(record), 7)

    def test_j_rule(self):
        self.assertEqual(audit.verdict_j({"median": 1.3, "ci95": [1.25, 1.4]}), "SUPPORTED")
        self.assertEqual(audit.verdict_j({"median": 1.3, "ci95": [1.1, 1.4]}), "INDETERMINATE")
        self.assertEqual(audit.verdict_j({"median": 0.84, "ci95": [0.84, 0.84]}), "NOT_SUPPORTED")

    def test_r_rule_needs_b10_exact(self):
        pair = {"median": 18.7, "ci95": [18.7, 18.7]}
        self.assertEqual(audit.verdict_r(pair, True), "SUPPORTED")
        self.assertEqual(audit.verdict_r(pair, False), "NOT_SUPPORTED")
        self.assertEqual(audit.verdict_r({"median": 1.9, "ci95": [1.8, 2.0]}, True), "NOT_SUPPORTED")


class Mutants(unittest.TestCase):
    def assert_rejected(self, records, summary, units=None):
        problems, _ = audit.check(records, set(units or UNITS), summary)
        self.assertTrue(problems)

    def test_flipped_l2_value(self):
        records, summary = fixture()
        # A change to one unit can leave the median over units unchanged; single-record tampering is caught by
        # the sha256 binding (test_wrong_hash_and_wrong_stream). Here every B10 warm value moves, so the
        # recomputed ratios no longer equal the hardware summary.
        for record in records:
            if record["config"] == "B10":
                record["l2"][3:] = [v + 50 for v in record["l2"][3:]]
        self.assert_rejected(records, summary)

    def test_missing_unit(self):
        records, summary = fixture()
        self.assert_rejected(records[3:], summary)

    def test_non_exact_cell(self):
        records, summary = fixture()
        records[5]["exact"] = False
        self.assert_rejected(records, summary)

    def test_mismatched_hop(self):
        records, summary = fixture()
        records[5]["hops_ok"] -= 1
        self.assert_rejected(records, summary)

    def test_wrong_hardware_verdict(self):
        records, summary = fixture()
        summary = copy.deepcopy(summary)
        summary["rows"]["G10b-J"]["verdict"] = "SUPPORTED"
        self.assert_rejected(records, summary)

    def test_wrong_hash_and_wrong_stream(self):
        records, _ = fixture()
        with tempfile.TemporaryDirectory() as tmp:
            raw = Path(tmp)
            data = json.dumps(records[0]).encode()
            (raw / "a.json").write_bytes(data)
            manifest = json.dumps({"files": {"ecg5_flat/1.npy": "s1"}}).encode()

            def show(sums):
                return lambda repo, path, commit: sums if path.endswith("raw_cells.sha256") else manifest
            with mock.patch.object(audit, "git_show", show(f"{'0' * 64} *a.json\n".encode())):
                with self.assertRaises(ValueError):
                    audit.load(Path("."), raw, "x")
            good = f"{audit.sha(data)} *a.json\n".encode()
            with mock.patch.object(audit, "git_show", show(good)):
                self.assertEqual(len(audit.load(Path("."), raw, "x")[0]), 1)
            (raw / "a.json").write_bytes(json.dumps(dict(records[0], stream_sha256="other")).encode())
            bad_stream = f"{audit.sha((raw / 'a.json').read_bytes())} *a.json\n".encode()
            with mock.patch.object(audit, "git_show", show(bad_stream)):
                with self.assertRaises(ValueError):
                    audit.load(Path("."), raw, "x")


if __name__ == "__main__":
    unittest.main()
