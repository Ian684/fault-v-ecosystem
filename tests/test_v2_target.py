"""The locked 2.0 target: manifest checks, ACTIVE only with passing activation evidence (ADR 0025), staged opt-in."""
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import fv
from fv import CONTRACTS, load_profile, staged_v2_target, verify_v2_targets


class V2TargetTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.dir = Path(self.temp.name)
        for name in ("target.lock.json", "fv2-pynq-k4_75.target.json", "fv2-pynq-h2t-k4_62.target.json"):
            shutil.copy(CONTRACTS / name, self.dir / name)

    def tearDown(self):
        self.temp.cleanup()

    def test_locked_manifest_verifies(self):
        result = verify_v2_targets(None, self.dir)["fv2-pynq-k4_75"]
        self.assertEqual(result["status"], "ACTIVE")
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

    def write_entry(self, **change):
        lock = json.loads((self.dir / "target.lock.json").read_text(encoding="utf-8"))
        entry = {**lock["v2_targets"][0], **change}
        (self.dir / "target.lock.json").write_text(json.dumps({**lock, "v2_targets": [entry]}), encoding="utf-8")
        return entry

    def test_active_requires_activation_evidence(self):
        entry = self.write_entry()
        for activation in (None, {**entry["activation"], "board_receipt": ""},
                           {**entry["activation"], "board_receipt": "k7-v2-board-20261210T999999Z-00000000"},
                           # A receipt for another target or a failed run cannot activate it.
                           {**entry["activation"], "rtl_receipts": ["k4-os-model-fit-20261204T100125Z-30784f6b"]},
                           # REL02 delta D13: hashes are pinned, the board receipt must be a board run of this
                           # target, and the ADR must exist.
                           {**entry["activation"], "receipt_sha256": {}},
                           {**entry["activation"], "board_receipt": entry["activation"]["rtl_receipts"][0]},
                           {**entry["activation"], "adr": "docs/adr/9999-missing.md"}):
            self.write_entry(activation=activation)
            with self.assertRaisesRegex(ValueError, "invalid 2.0 target entry"):
                verify_v2_targets(None, self.dir)

    def test_staged_target_needs_explicit_opt_in(self):
        self.write_entry(status="APPROVED_STAGED")
        with mock.patch.object(fv, "CONTRACTS", self.dir):
            with self.assertRaisesRegex(ValueError, "UNSUPPORTED_TARGET.*APPROVED_STAGED"):
                staged_v2_target("fv2-pynq-k4_75", False)
            self.assertEqual(staged_v2_target("fv2-pynq-k4_75", True)[0]["status"], "APPROVED_STAGED")

    def test_active_target_needs_no_flag(self):
        self.assertEqual(staged_v2_target("fv2-pynq-k4_75", False)[0]["status"], "ACTIVE")

    def test_second_target_is_active(self):
        # ADR 0041 staged the H2T target; ADR 0045 activated it after its board run. Both are ACTIVE now and the
        # staged refusal is still covered by test_staged_target_needs_explicit_opt_in.
        result = verify_v2_targets(None, self.dir)
        self.assertEqual(result["fv2-pynq-h2t-k4_62"]["status"], "ACTIVE")
        self.assertEqual(result["fv2-pynq-k4_75"]["status"], "ACTIVE")
        h2t = staged_v2_target("fv2-pynq-h2t-k4_62", False)[1]
        self.assertEqual(h2t["isa"]["march"], "rv32im_zicsr")
        # Its manifest leaves the stream format to the first target; v2 compile needs it for both.
        self.assertEqual(h2t["stream"], staged_v2_target("fv2-pynq-k4_75", False)[1]["stream"])

    def test_tampered_second_manifest_rejected(self):
        path = self.dir / "fv2-pynq-h2t-k4_62.target.json"
        path.write_bytes(path.read_bytes().replace(b'"rv32im_zicsr"', b'"rv32im"', 1))
        with self.assertRaisesRegex(ValueError, "fv2-pynq-h2t-k4_62 manifest hash"):
            verify_v2_targets(None, self.dir)
        path.unlink()
        with self.assertRaises(OSError):
            verify_v2_targets(None, self.dir)

    def test_not_a_v1_profile(self):
        with self.assertRaisesRegex(ValueError, "UNSUPPORTED_TARGET"):
            load_profile("fv2-pynq-k4_75")


if __name__ == "__main__":
    unittest.main()
