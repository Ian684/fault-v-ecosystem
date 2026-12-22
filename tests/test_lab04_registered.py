"""Tests for tests/lab04_registered.py. Run: python -B -m unittest tests.test_lab04_registered"""
import statistics
import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import lab04_registered as lab  # noqa: E402

UNITS = [str(u) for u in range(100, 130)]
HOPS = 13


def cell(factor, n=30, warm=HOPS - 3, jitter=0.0):
    rng = np.random.default_rng(7)
    out = {}
    for i, u in enumerate(UNITS[:n]):
        scale = 1000 * (1 + 0.01 * i) * factor * (1 + jitter * rng.standard_normal())
        out[u] = {"status": "OK", "exact": True, "values": [99999] * 3 + [scale] * warm}
    return out


class Registration(unittest.TestCase):
    def test_template_refuses_to_run(self):
        with self.assertRaisesRegex(ValueError, "registration incomplete: .*hardware_commit"):
            lab.check_registration(lab.REGISTRATION)

    def test_filled_registration_passes(self):
        filled = {k: ("x" if v == lab.TO_FILL else v) for k, v in lab.REGISTRATION.items()}
        self.assertIs(lab.check_registration(filled), filled)


class Compare(unittest.TestCase):
    def test_warmup_is_dropped(self):
        self.assertEqual(lab.unit_median([9, 9, 9, 1, 2, 3], 3), 2)
        with self.assertRaises(ValueError):
            lab.unit_median([1, 2, 3], 3)

    def test_clear_candidate_win(self):
        r = lab.compare(cell(3.0), cell(1.0), UNITS, HOPS)
        self.assertEqual((r["n_units"], r["n_ok"], r["failed_or_missing"]), (30, 30, []))
        self.assertAlmostEqual(r["median"], 3.0)
        self.assertEqual(r["verdict"], "CANDIDATE_FASTER")

    def test_baseline_win_and_no_claim(self):
        self.assertEqual(lab.compare(cell(0.5), cell(1.0), UNITS, HOPS)["verdict"], "BASELINE_FASTER")
        self.assertEqual(lab.compare(cell(1.03), cell(1.0), UNITS, HOPS)["verdict"], "NO_CLAIM")  # under 5%

    def test_ci_straddling_one_is_no_claim(self):
        base = cell(1.0)
        for i, u in enumerate(UNITS):
            base[u]["values"][3:] = [1000 * (1 + 0.01 * i) * (1.6 if i % 2 else 0.7)] * 10
        r = lab.compare(base, cell(1.0), UNITS, HOPS)
        self.assertLess(r["ci95"][0], 1)
        self.assertEqual(r["verdict"], "NO_CLAIM")

    def test_fewer_than_30_units_is_limited(self):
        r = lab.compare(cell(3.0, n=29), cell(1.0, n=29), UNITS[:29], HOPS)
        self.assertEqual(r["verdict"], "LIMITED")

    def test_failures_stay_in_the_denominator(self):
        for mutate in ("status", "exact", "missing"):
            with self.subTest(mutate=mutate):
                base = cell(3.0)
                if mutate == "status":
                    base[UNITS[4]]["status"] = "TIMEOUT"
                elif mutate == "exact":
                    base[UNITS[4]]["exact"] = False
                else:
                    del base[UNITS[4]]
                r = lab.compare(base, cell(1.0), UNITS, HOPS)
                self.assertEqual((r["n_units"], r["n_ok"], r["failed_or_missing"]), (30, 29, [UNITS[4]]))
                self.assertEqual(r["verdict"], "INCOMPLETE")

    def test_both_sides_use_the_registered_hops_only(self):
        cand = cell(1.0)
        for record in cand.values():
            record["values"] += [1] * 50                    # the candidate ran the whole record; its later hops differ
        self.assertAlmostEqual(lab.compare(cell(3.0), cand, UNITS, HOPS)["median"], 3.0)
        base = cell(3.0)
        base[UNITS[7]]["values"].pop()
        r = lab.compare(base, cand, UNITS, HOPS)
        self.assertEqual((r["failed_or_missing"], r["verdict"]), ([UNITS[7]], "INCOMPLETE"))

    def test_unregistered_or_duplicate_units_are_refused(self):
        base = cell(3.0)
        base["999"] = base[UNITS[0]]
        with self.assertRaisesRegex(ValueError, "unregistered"):
            lab.compare(base, cell(1.0), UNITS, HOPS)
        with self.assertRaisesRegex(ValueError, "duplicate"):
            lab.compare(cell(3.0), cell(1.0), UNITS + UNITS[:1], HOPS)

    def test_bootstrap_depends_on_registered_order(self):
        # Same multiset of ratios, different order: the median is equal, the draws are not.
        base, cand = cell(1.0, jitter=0.3), cell(1.0)
        a = lab.compare(base, cand, UNITS, HOPS)
        b = lab.compare(base, cand, list(reversed(UNITS)), HOPS)
        self.assertEqual(a["median"], b["median"])
        self.assertNotEqual(a["ci95"], b["ci95"])

    def test_cell_median_is_the_median_of_unit_ratios(self):
        # The bootstrap itself is checked against archived receipts in tests/test_paired_stats.py.
        ratios = [1 + 0.013 * i for i in range(30)]
        self.assertEqual(statistics.median(ratios), lab.compare(
            {u: {"status": "OK", "exact": True, "values": [0, 0, 0, r]} for u, r in zip(UNITS, ratios)},
            {u: {"status": "OK", "exact": True, "values": [0, 0, 0, 1]} for u in UNITS}, UNITS, 4)["median"])


if __name__ == "__main__":
    unittest.main()
