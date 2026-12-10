"""`fv doctor` reports tools it cannot run with section 13 codes (REL02 R8)."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fv import probe


class ProbeTests(unittest.TestCase):
    def test_missing_tool_has_tool_missing_code(self):
        result = probe(["fv-doctor-no-such-tool-0f3a", "--version"])
        self.assertEqual((result["exit"], result["code"]), (None, "TOOL_MISSING"))

    def test_present_tool_has_no_code(self):
        result = probe([sys.executable, "--version"])
        self.assertEqual(result["exit"], 0)
        self.assertNotIn("code", result)


if __name__ == "__main__":
    unittest.main()
