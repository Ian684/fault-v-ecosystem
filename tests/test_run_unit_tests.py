"""The suite runner must report a failing module, an empty one, and one that needs another module to run first."""
import contextlib
import io
import locale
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
           "test_e_skips.py": HEAD + "self.skipTest('no board')\n",
           "test_f_skips.py": "import unittest\n\n\n@unittest.skip('no \u677f\u5b50')\nclass T(unittest.TestCase):\n"
                              "    def test_a(self):\n        \"\"\"First line.\"\"\"\n\n    def test_b(self):\n        pass\n",
           # unittest counts no test at all when setUpClass skips the class
           "test_g_skips.py": "import unittest\n\n\nclass T(unittest.TestCase):\n    @classmethod\n    def setUpClass(cls):\n"
                              "        raise unittest.SkipTest('no WSL')\n\n    def test(self):\n        pass\n"}


class RunnerTests(unittest.TestCase):
    def suite(self, names, *options):
        with tempfile.TemporaryDirectory() as temp:
            (Path(temp) / "tests").mkdir()
            for name in names:
                (Path(temp) / "tests" / name).write_text(MODULES[name], encoding="utf-8")
            out = io.StringIO()
            with patch.object(runner, "ROOT", Path(temp)), patch.object(sys, "argv", ["run_unit_tests.py", *options]), \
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
        self.assertNotIn("SKIPPED", text)
        code, text = self.suite(["test_g_skips.py"], "--list-skipped")
        self.assertEqual(code, 0)
        self.assertIn("SKIPPED test_g_skips.T: 'no WSL'", text)

    def test_every_skipped_test_is_named_with_its_reason(self):
        code, text = self.suite(["test_a_good.py", "test_e_skips.py", "test_f_skips.py"], "--list-skipped")
        code_page = locale.getpreferredencoding(False)      # what it cannot write arrives escaped
        reason = "no \u677f\u5b50".encode(code_page, "backslashreplace").decode(code_page)
        self.assertEqual((code, [line for line in text.splitlines() if line.startswith("SKIPPED")]),
                         (0, ["SKIPPED test_e_skips.T.test: 'no board'", f"SKIPPED test_f_skips.T.test_a: '{reason}'",
                              f"SKIPPED test_f_skips.T.test_b: '{reason}'"]))
        with patch.object(runner, "SKIPPED", runner.re.compile("^$ (.) (.)")), self.assertRaisesRegex(ValueError, "but named 0"):
            self.suite(["test_e_skips.py"], "--list-skipped")


if __name__ == "__main__":
    unittest.main()
