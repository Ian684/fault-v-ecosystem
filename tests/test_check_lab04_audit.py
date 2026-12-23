import copy
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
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


class Repeat(unittest.TestCase):
    """A small repository in place of the hardware's: its audit program writes the file that lies next to it."""
    PROGRAM = "import pathlib, sys\npathlib.Path(sys.argv[-1]).write_bytes((pathlib.Path(__file__).parent / 'answer').read_bytes())\n"

    def setUp(self):
        self.repository = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.repository, ignore_errors=True)
        self.work = self.repository / "work"
        self.found = dict(ecosystem_commit="7aa3ad8bc1d1e892b4762023e018136d5d801df1", run_id="lab04-registered-20261223T052023Z-6eee3e7a",
                          comparisons=copy.deepcopy(OURS))

    def repeat(self, answer=None, program=None):
        """Commit the program and its result, then change the working copy as asked and repeat the audit."""
        folder = self.repository / check.PROGRAMS
        for path in (folder, self.repository / "results", self.work):
            path.mkdir(parents=True, exist_ok=True)
        raw = json.dumps(self.found).encode()
        (folder / "audit.py").write_text(self.PROGRAM, encoding="utf8", newline="\n")
        (self.repository / "results/audit.json").write_bytes(raw)
        git = ["git", "-C", str(self.repository), "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "core.autocrlf=false"]
        for command in (["init", "-q"], ["add", check.PROGRAMS, "results"], ["commit", "-q", "-m", "t"]):
            subprocess.run([*git, *command], check=True, capture_output=True)
        (folder / "answer").write_bytes(raw if answer is None else answer)
        if program:
            (folder / "audit.py").write_text(program, encoding="utf8", newline="\n")
        return check.repeat(self.repository, Path(sys.executable), "HEAD", "results", "audit.json", self.work)

    def test_the_same_bytes_and_the_same_numbers(self):
        raw, record = self.repeat()
        self.assertEqual((json.loads(raw), record["comparisons_that_agree"], record["audits"]), (self.found, 12, self.found["run_id"]))

    def test_refusals(self):
        for answer, program, message in ((b"{}", None, "another result now"), (None, self.PROGRAM + "# changed\n", "not the committed program"),
                                         (None, None, "the two sides differ"), (None, None, "a run failed"),
                                         (None, None, "did not pass")):
            with self.subTest(message):
                self.setUp()
                if "sides" in message:
                    self.found["comparisons"][3]["median"] += 1e-9
                if "pass" in message:
                    self.found["verdict"] = "FAIL"
                if "failed" in message:
                    self.found["comparisons"][3]["reasons"] = {"9": "no trace"}
                with self.assertRaisesRegex(ValueError, message):
                    self.repeat(answer, program)

    def test_a_program_that_stops(self):
        self.PROGRAM = "raise SystemExit('no approval')\n"
        with self.assertRaisesRegex(ValueError, "no approval"):
            self.repeat()


if __name__ == "__main__":
    unittest.main()
