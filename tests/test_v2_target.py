"""The locked 2.0 target manifest is verified but stays unusable as a build target (CT08)."""
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fv import CONTRACTS, load_profile, verify_v2_targets


class V2TargetTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.dir = Path(self.temp.name)
        for name in ("target.lock.json", "fv2-pynq-k4_75.target.json"):
            shutil.copy(CONTRACTS / name, self.dir / name)

    def tearDown(self):
        self.temp.cleanup()

    def test_locked_manifest_verifies(self):
        result = verify_v2_targets(None, self.dir)["fv2-pynq-k4_75"]
        self.assertEqual(result["status"], "APPROVED_STAGED")
        self.assertEqual(result["hardware_commit"], "f7272017389aeddd950f2be43f3a36c1217891fd")

    def test_tampered_manifest_rejected(self):
        path = self.dir / "fv2-pynq-k4_75.target.json"
        path.write_bytes(path.read_bytes().replace(b'"rv32i_zmmul"', b'"rv32im"', 1))
        with self.assertRaisesRegex(ValueError, "manifest hash"):
            verify_v2_targets(None, self.dir)

    def test_path_escape_and_unapproved_status_rejected(self):
        lock = json.loads((self.dir / "target.lock.json").read_text(encoding="utf-8"))
        for change in ({"manifest": "../fv2-pynq-k4_75.target.json"}, {"status": "PROPOSED"}):
            (self.dir / "target.lock.json").write_text(
                json.dumps({**lock, "v2_targets": [{**lock["v2_targets"][0], **change}]}), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "invalid 2.0 target entry"):
                verify_v2_targets(None, self.dir)

    def test_not_a_build_target_before_adoption(self):
        with self.assertRaisesRegex(ValueError, "UNSUPPORTED_TARGET"):
            load_profile("fv2-pynq-k4_75")


if __name__ == "__main__":
    unittest.main()
