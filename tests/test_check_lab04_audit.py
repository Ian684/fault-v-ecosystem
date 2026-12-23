import copy
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_lab04_audit as check  # noqa: E402

OURS = json.loads((check.ROOT / "evidence/lab04-registered-20261223T052023Z-6eee3e7a/audit.json").read_bytes())["comparisons"]


class Differences(unittest.TestCase):
    def test_every_field_counts(self):
        self.assertEqual(check.differences(copy.deepcopy(OURS), OURS), [])
        where = ("B3", "ecg5_flat", 32)
        unit = OURS[0]["failed_or_missing"] or next(iter(OURS[0]["cycles"]))
        for name, value in dict(candidate="B9", hops=70, primary=True, n_units=31, n_ok=29, failed_or_missing=["9"], verdict="NO_CLAIM",
                                median=OURS[0]["median"] + 1e-9, ci95=[OURS[0]["ci95"][0], OURS[0]["ci95"][1] * (1 + 1e-9)],
                                cycles=OURS[0]["cycles"] | {unit: [0, 0]}).items():
            with self.subTest(name):
                self.assertEqual(check.differences([OURS[0] | {name: value}, *OURS[1:]], OURS), [where])
        self.assertEqual(check.differences(OURS[1:], OURS), [where])
        self.assertEqual(check.differences(OURS, OURS[1:]), [where])
        tiny = [OURS[0] | dict(ci95=[v * (1 + 1e-14) for v in OURS[0]["ci95"]]), *OURS[1:]]
        self.assertEqual(check.differences(tiny, OURS), [])


if __name__ == "__main__":
    unittest.main()
