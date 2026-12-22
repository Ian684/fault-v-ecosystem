"""The suite runner must report a failing module, an empty one, and one that needs another module to run first."""
import contextlib
import io
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_unit_tests as runner  # noqa: E402

HEAD = "import sys\nimport unittest\n\n\nclass T(unittest.TestCase):\n    def test(self):\n        "
MODULES = {"test_a_good.py": HEAD + "sys.path.append('added by a')\n",
           "test_b_needs_a.py": HEAD + "self.assertIn('added by a', sys.path)\n",
           "test_c_fails.py": HEAD + "self.fail()\n",
           "test_d_empty.py": "",
           "test_e_skips.py": HEAD + "self.skipTest('no board')\n"}


class RunnerTests(unittest.TestCase):
    def suite(self, names):
        with tempfile.TemporaryDirectory() as temp:
            (Path(temp) / "tests").mkdir()
            for name in names:
                (Path(temp) / "tests" / name).write_text(MODULES[name], encoding="ascii")
            out = io.StringIO()
            with patch.object(runner, "ROOT", Path(temp)), patch.object(sys, "argv", ["run_unit_tests.py"]), \
                    contextlib.redirect_stdout(out):
                code = runner.main()
        return code, out.getvalue()

    def test_every_kind_of_bad_module_is_named(self):
        code, text = self.suite(MODULES)
        self.assertEqual(code, 1)
        self.assertIn("\nFAILED: test_b_needs_a.py, test_c_fails.py, test_d_empty.py\n", text)

    def test_good_modules_pass_and_are_counted(self):
        code, text = self.suite(["test_a_good.py", "test_e_skips.py"])
        self.assertEqual(code, 0)
        self.assertIn("Ran 2 tests in 2 modules", text)
        self.assertIn("skipped 1\nOK\n", text)


if __name__ == "__main__":
    unittest.main()
