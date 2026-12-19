"""Board session kit (ADR 0043): staged files match their hashes and locks, revoke undoes every install step."""
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
BIT = ROOT.parent / "Fault_V2_Diamond/fault-v/v2/fpga/g8_board/out/K4_75/K4_75.bit"


@unittest.skipUnless(BIT.is_file(), "needs the local K4_75 bitstream (not in Git)")
class BoardSessionKitTests(unittest.TestCase):
    def test_kit(self):
        with tempfile.TemporaryDirectory(dir=ROOT / ".tooling") as temp:
            out = Path(temp) / "stage"
            done = subprocess.run([sys.executable, "-B", str(ROOT / "tests/make_board_session.py"), "--out", str(out)],
                                  capture_output=True, text=True, timeout=120)
            self.assertEqual(done.returncode, 0, done.stderr)
            for line in (out / "SHA256SUMS").read_text().splitlines():
                digest, name = line.split("  ")
                self.assertEqual(sha256((out / name).read_bytes()).hexdigest(), digest, name)
            lock = json.loads((ROOT / "contracts/fv2-pynq-k4_75.target.json").read_text(encoding="utf-8"))
            self.assertEqual(sha256((out / "fv2.bit").read_bytes()).hexdigest(), lock["board"]["bitstream"]["sha256"])
            self.assertEqual((out / "fv2_board_run.py").read_bytes(),
                             (ROOT / "packages/fault-sdk/v2_board_run.py").read_bytes())
            install, revoke = (out / "board_install.sh").read_text(), (out / "owner_revoke.sh").read_text()
            for added, removed in (("/etc/sudoers.d/fv2-board", "/etc/sudoers.d/fv2-board"),
                                   ("/usr/local/sbin/fv2_board_run.py", "/usr/local/sbin/fv2_board_run.py"),
                                   ("/usr/local/share/fv2-board", "rm -rf /usr/local/share/fv2-board"),
                                   ("authorized_keys", '/faultv-board/d')):
                self.assertIn(added, install)
                self.assertIn(removed, revoke)
            session = (out / "session.ps1").read_text(encoding="utf-8-sig")
            self.assertLess(session.index("Step 'install'"), session.index("finally"))
            self.assertGreater(session.index("Step 'revoke'"), session.index("finally"))
            self.assertIn("-Interactive", session[session.index("Step 'install'"):][:40])


if __name__ == "__main__":
    unittest.main()
