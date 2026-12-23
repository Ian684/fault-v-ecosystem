"""Synthetic G10b tests. No hardware checkout or PTB-XL data required."""
from hashlib import sha256
from pathlib import Path
import sys
import unittest

try:
    import numpy as np
except ModuleNotFoundError:
    raise unittest.SkipTest("numpy is not installed in this interpreter") from None

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_g10b_accuracy_audit as audit  # noqa: E402


class AccuracyAudit(unittest.TestCase):
    def test_fold_and_diagnostic_superclasses(self):
        statements = [{"": code, "diagnostic": flag, "diagnostic_class": label}
                      for code, flag, label in [("a", "1", "MI"), ("b", "1.0", "MI"),
                                                ("c", "1", "CD"), ("d", "0", "CD")]]
        database = [dict(ecg_id=str(i), patient_id="17.0", filename_hr="signal", strat_fold=str(fold),
                         scp_codes=str(dict.fromkeys(codes, 0.0)))
                    for i, (fold, codes) in enumerate([(9, "a"), (10, "abd"), (10, "ac"),
                                                       (10, "dx"), (10, "c")])]
        self.assertEqual(audit.fold10(statements, database), {1: (17, 1, "signal"), 4: (17, 3, "signal")})

    def test_interleaved_lead_and_warm_windows(self):
        header = "rec 12 500 5000\n" + "".join(
            f"rec.dat 16 1000.0(0)/mV 16 0 0 0 0 {name}\n" for name in ["I", "III", "II", *range(9)])
        raw = np.arange(60000, dtype="<i2").reshape(5000, 12)
        loaded = audit.lead(header.encode(), raw.tobytes(), "rec")
        np.testing.assert_array_equal(loaded, raw[:, 2])
        self.assertEqual(list(audit.ends(len(loaded))), [1535, 2047, 2559, 3071, 3583, 4095, 4607])
        self.assertEqual(len(audit.ends(1535)), 0)
        self.assertEqual(len(audit.ends(1536)), 1)

    def test_patient_blocks(self):
        # Patient 8 contributes two records together, one correct. Patient 1 is perfect.
        hits = np.array([[True], [True], [False]])
        self.assertEqual(audit.bootstrap([8, 1, 8], hits), [0.5, 1.0])
        self.assertEqual(audit.bootstrap([8, 8, 8], hits), [2/3, 2/3])

    def test_scores_and_mutants(self):
        predicted = np.array([[0, 0], [0, 1], [2, 2], [3, 3], [4, 4]])
        truth = [0, 1, 2, 3, 4]
        patients = [3, 3, 4, 5, 6]
        result = audit.metrics(truth, predicted, patients)
        matrix = (np.eye(5, dtype=int) * 2).tolist()
        matrix[1][:2] = [1, 1]
        self.assertEqual(result["confusion_matrix"], matrix)
        self.assertEqual(result["int8_acc"], 0.9)
        self.assertAlmostEqual(result["int8_macro_f1"], (4/5 + 2/3 + 3)/5)
        self.assertFalse(audit.compare(result, result))
        flipped = audit.metrics([1, *truth[1:]], predicted, patients)
        dropped = audit.metrics(truth[:-1], predicted[:-1], patients[:-1])
        self.assertIn("confusion_matrix", audit.compare(flipped, result))
        self.assertIn("windows", audit.compare(dropped, result))

    def test_model_lock(self):
        digest = sha256(b"model").hexdigest()
        self.assertEqual(audit.checked(b"model", digest, "flat"), b"model")
        with self.assertRaisesRegex(ValueError, "flat: SHA256"):
            audit.checked(b"mutant", digest, "flat")


if __name__ == "__main__":
    unittest.main()
