"""Candidate board runner for two locked targets (ADR 0043), pending an independent review before it may replace
packages/fault-sdk/v2_board_run.py (release_check.REVIEWED_RUNNERS is not changed by its author)."""
import difflib
from hashlib import sha256
import importlib.util
import json
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
CANDIDATE = ROOT / "packages/fault-sdk/v2_board_run_h2t_candidate.py"
REVIEWED = ROOT / "packages/fault-sdk/v2_board_run.py"
spec = importlib.util.spec_from_file_location("v2_board_run_candidate", CANDIDATE)
runner = importlib.util.module_from_spec(spec)
spec.loader.exec_module(runner)


class CandidateRunnerTests(unittest.TestCase):
    def test_each_locked_target_has_its_own_approved_bitstream(self):
        for target in (runner.TARGET, runner.H2T_TARGET):
            manifest = json.loads((ROOT / f"contracts/{target}.target.json").read_text(encoding="utf-8"))
            directory, hashes = runner.approved(target)
            self.assertEqual(hashes, {"fv2.bit": manifest["board"]["bitstream"]["sha256"],
                                      "fv2.hwh": manifest["board"]["hwh"]["sha256"]})
            registers = manifest["board"]["expected_registers"]
            self.assertEqual(runner.IDENTITY, (int(registers["ID"], 16), registers["CAND_ID"], int(registers["PARAMS"], 16)))
            self.assertTrue(directory.startswith("/usr/local/share/fv2-board"))
        self.assertNotEqual(runner.approved(runner.TARGET)[0], runner.approved(runner.H2T_TARGET)[0])
        with self.assertRaises(runner.Rejected):
            runner.approved("fv2-pynq-other")

    def test_candidate_changes_only_target_selection(self):
        # Every changed line of the reviewed runner concerns the target table or the per-target bitstream choice.
        old = REVIEWED.read_text(encoding="utf-8").splitlines()
        new = CANDIDATE.read_text(encoding="utf-8").splitlines()
        removed = [line[1:] for line in difflib.unified_diff(old, new, lineterm="", n=0)
                   if line.startswith("-") and not line.startswith("---")]
        allowed = ("TARGET", "BITSTREAM", "approved", "Device-side runner", "bundle is not for", "bitstream_sha256")
        self.assertTrue(removed)
        for line in removed:
            self.assertTrue(any(word in line for word in allowed), line)

    def test_candidate_is_not_yet_reviewed(self):
        lab = ROOT / "packages/fault-lab/release_check.py"
        spec_ = importlib.util.spec_from_file_location("release_check_for_candidate", lab)
        release_check = importlib.util.module_from_spec(spec_)
        spec_.loader.exec_module(release_check)
        digest = sha256(CANDIDATE.read_bytes()).hexdigest()
        self.assertNotIn(digest, release_check.REVIEWED_RUNNERS)   # flips when a reviewer accepts it


if __name__ == "__main__":
    unittest.main()
