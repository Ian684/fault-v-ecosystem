"""The tool that takes conditions out must report exactly the ones that no test looks at."""
import contextlib
import io
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import mutate_refusals  # noqa: E402

GATE = '''def refused(age, name):
    if age < 0 or not name:
        return True
    return name in {"root", "admin"}
'''
TESTS = '''import unittest
import small_gate


class T(unittest.TestCase):
    def test(self):
        self.assertTrue(small_gate.refused(-1, "x"))
        self.assertTrue(small_gate.refused(1, "root"))
        self.assertEqual(small_gate.refused(1, "x"), ANSWER)
'''


class MutateTests(unittest.TestCase):
    def run_tool(self, answer):
        with tempfile.TemporaryDirectory() as temp:
            (Path(temp) / "small_gate.py").write_text(GATE, encoding="ascii")
            (Path(temp) / "test_small_gate.py").write_text(TESTS.replace("ANSWER", answer), encoding="ascii")
            out = io.StringIO()
            with patch.dict(os.environ, PYTHONPATH=temp), contextlib.redirect_stdout(out), \
                    patch.object(sys, "argv", ["tool", str(Path(temp) / "small_gate.py"), "test_small_gate"]):
                code = mutate_refusals.main()
            self.assertEqual((Path(temp) / "small_gate.py").read_text(encoding="ascii"), GATE)
        return code, out.getvalue().splitlines()

    def test_only_the_untested_conditions_are_named(self):
        self.assertEqual(self.run_tool("False"), (1, [
            "NOT NOTICED  line 2: not name  ->  False", "NOT NOTICED  line 4: \"admin\"  ->  '(removed)'",
            "6 changes, 2 not noticed"]))

    def test_failing_tests_prove_nothing(self):
        with self.assertRaisesRegex(SystemExit, "fail on the unchanged file"):
            self.run_tool("True")


if __name__ == "__main__":
    unittest.main()
