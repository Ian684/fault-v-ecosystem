"""The LAB04 ECG pilot must verify from its archive, and changed traces must be rejected."""
import contextlib
import importlib.util
import io
import json
from pathlib import Path
import sys
import tarfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
RUN = ROOT / "evidence/lab04-ecg-pilot-20261222T081335Z-b7487064"
sys.path.insert(0, str(ROOT / "tests"))
pilot = None
if importlib.util.find_spec("numpy"):
    import run_lab04_ecg as pilot


@unittest.skipUnless(pilot and pilot.TUNE.is_dir() and pilot.probe.HW.is_dir(),
                     "needs numpy, the hardware repository and its PTB-XL tune streams")
class PilotTests(unittest.TestCase):
    def test_archive_verifies(self):
        with contextlib.redirect_stdout(io.StringIO()) as out:
            pilot.verify(RUN)
        self.assertIn("48 runs and 2688 exact hops, 288 mutations rejected", out.getvalue())

    def test_changed_traces_are_rejected(self):
        receipt = json.loads((RUN / "receipt.json").read_bytes())
        cell = next(c for c in receipt["cells"] if (c["model"], c["hop"]) == ("ecg5_gap", 256))
        with tarfile.open(RUN / "traces.tar.gz") as tar:
            logs = {m.name.removesuffix(".log"): tar.extractfile(m).read().decode() for m in tar if "ecg5_gap_256" in m.name}
        self.assertEqual(len(pilot.audit([cell], receipt["runs"], logs)["runs"]), 6)
        name = "B5_ecg5_gap_256_tune"
        lines = logs[name].splitlines()
        ports = [i for i, line in enumerate(lines) if line.startswith("PORT")]
        stack = next(line for line in lines if line.startswith("STACK"))
        changes = {
            "a logit": lines[:ports[2]] + [lines[ports[2]][:-1] + ("0" if lines[ports[2]][-1] != "0" else "1")] + lines[ports[2] + 1:],
            "a missing hop": lines[:ports[0]] + lines[ports[7]:],
            "no clean halt": [line for line in lines if not line.startswith("HALT")],
            "stack in the data": [stack.rsplit(" ", 1)[0] + " " + stack.split()[1] if line == stack else line for line in lines],
        }
        for label, changed in changes.items():
            with self.subTest(label), self.assertRaises(ValueError):
                pilot.audit([cell], receipt["runs"], logs | {name: "\n".join(changed) + "\n"})


if __name__ == "__main__":
    unittest.main()
