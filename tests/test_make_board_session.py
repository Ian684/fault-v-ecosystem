"""Board session kit (ADR 0043): staged files match their hashes and locks, revoke undoes every install step.

The bitstreams are not in Git, so the kit is built from stand-in files with matching stand-in manifests; the real
bitstreams are checked against the real locks by make_board_session.py itself at session time."""
from contextlib import redirect_stdout
from hashlib import sha256
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))
import make_board_session as kit  # noqa: E402


class BoardSessionKitTests(unittest.TestCase):
    def build(self, temp, corrupt=False):
        hardware, contracts = temp / "hw", temp / "contracts"
        contracts.mkdir()
        for target, (stem, _) in kit.BITS.items():
            manifest = json.loads((ROOT / f"contracts/{target}.target.json").read_text(encoding="utf-8"))
            for ext, key in ((".bit", "bitstream"), (".hwh", "hwh")):
                path = hardware / (stem + ext)
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(f"stand-in {target}{ext}".encode())
                manifest["board"][key]["sha256"] = sha256(path.read_bytes()).hexdigest()
            if corrupt:
                (hardware / (stem + ".bit")).write_bytes(b"tampered")
            (contracts / f"{target}.target.json").write_text(json.dumps(manifest), encoding="utf-8")
        out = temp / "stage"
        with mock.patch.object(kit, "HARDWARE", hardware), mock.patch.object(kit, "CONTRACTS", contracts), \
                mock.patch.object(sys, "argv", ["make_board_session.py", "--out", str(out)]), \
                redirect_stdout(io.StringIO()):
            kit.main()
        return out, contracts

    def test_kit(self):
        with tempfile.TemporaryDirectory() as temp:
            out, contracts = self.build(Path(temp))
            for line in (out / "SHA256SUMS").read_text().splitlines():
                digest, name = line.split("  ")
                self.assertEqual(sha256((out / name).read_bytes()).hexdigest(), digest, name)
            lock = json.loads((contracts / "fv2-pynq-k4_75.target.json").read_text(encoding="utf-8"))
            self.assertEqual(sha256((out / "fv2.bit").read_bytes()).hexdigest(), lock["board"]["bitstream"]["sha256"])
            self.assertTrue((out / "h2t/fv2.bit").is_file())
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

    def test_bitstream_differing_from_its_lock_is_refused(self):
        with tempfile.TemporaryDirectory() as temp:
            with self.assertRaisesRegex(SystemExit, "differs from its locked manifest"):
                self.build(Path(temp), corrupt=True)


if __name__ == "__main__":
    unittest.main()
