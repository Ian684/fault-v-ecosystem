"""Device-runner input handling (REL02 delta review D1-D3). POSIX only: run under WSL/Linux.

The runner is executed as root through one sudo rule, so every bundle read must be a single bounded read of a
regular file by fixed name, never through a link, and refusals must not echo caller paths or file content.
"""
from hashlib import sha256
import importlib.util
import json
import os
from pathlib import Path
import stat
import sys
import tempfile
import unittest
from unittest.mock import patch

RUNNER = Path(__file__).resolve().parents[1] / "packages/fault-sdk/v2_board_run.py"
spec = importlib.util.spec_from_file_location("v2_board_run", RUNNER)
runner = importlib.util.module_from_spec(spec)
spec.loader.exec_module(runner)


class ReviewedRunnerTests(unittest.TestCase):
    def test_runner_source_is_a_reviewed_revision(self):
        # Review L5: the host derives the expected runner hash from this source, so an unreviewed edit would become
        # the expectation. The source must hash to a revision release-check accepts.
        lab = Path(__file__).resolve().parents[1] / "packages/fault-lab/release_check.py"
        spec_ = importlib.util.spec_from_file_location("release_check_for_runner", lab)
        release_check = importlib.util.module_from_spec(spec_)
        spec_.loader.exec_module(release_check)
        self.assertIn(sha256(RUNNER.read_bytes()).hexdigest(), release_check.REVIEWED_RUNNERS)


class RunnerTargetTests(unittest.TestCase):
    def test_each_locked_target_has_its_own_approved_bitstream(self):
        # ADR 0043: the bundle names the target; each target's bitstream hashes come from its own locked manifest.
        root = Path(__file__).resolve().parents[1]
        for target in (runner.TARGET, runner.H2T_TARGET):
            manifest = json.loads((root / f"contracts/{target}.target.json").read_text(encoding="utf-8"))
            directory, hashes = runner.approved(target)
            self.assertEqual(hashes, {"fv2.bit": manifest["board"]["bitstream"]["sha256"],
                                      "fv2.hwh": manifest["board"]["hwh"]["sha256"]})
            registers = manifest["board"]["expected_registers"]
            self.assertEqual(runner.IDENTITY, (int(registers["ID"], 16), registers["CAND_ID"],
                                               int(registers["PARAMS"], 16)))
        self.assertNotEqual(runner.approved(runner.TARGET)[0], runner.approved(runner.H2T_TARGET)[0])
        with self.assertRaises(runner.Rejected):
            runner.approved("fv2-pynq-other")


@unittest.skipIf(os.name != "posix", "uses POSIX dir_fd, links and FIFOs")
class RunnerInputTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.bundle = self.root / "bundle"
        self.bundle.mkdir()
        self.write(b"00000000 00000013\n10000000 00000001\n", b"\x01\x00\x00\x00")

    def tearDown(self):
        self.temp.cleanup()

    def write(self, load, stream, **change):
        (self.bundle / "load.hex").write_bytes(load)
        (self.bundle / "stream.bin").write_bytes(stream)
        manifest = {"target": runner.TARGET, "mode": "halt", "results": 1,
                    "files_sha256": {"load.hex": sha256(load).hexdigest(), "stream.bin": sha256(stream).hexdigest()}}
        manifest.update(change)
        (self.bundle / "manifest.json").write_text(json.dumps(manifest))

    def rejected(self, pattern, path=None):
        with self.assertRaisesRegex(runner.Rejected, pattern) as caught:
            runner.read_bundle(str(path or self.bundle))
        self.assertNotIn(str(self.root), str(caught.exception))

    def test_valid_bundle(self):
        manifest, loads, inputs = runner.read_bundle(str(self.bundle))
        self.assertEqual((loads, inputs), ([(0, 0x13), (0x10000000, 1)], [1]))

    def test_linked_bundle_file_refused(self):
        secret = self.root / "secret"
        secret.write_text("root:$6$hash:19000:0:99999:7:::\n")
        (self.bundle / "load.hex").unlink()
        (self.bundle / "load.hex").symlink_to(secret)
        self.rejected("load.hex cannot be opened")

    def test_linked_bundle_directory_refused(self):
        link = self.root / "link"
        link.symlink_to(self.bundle)
        self.rejected("directory cannot be opened", link)

    def test_fifo_and_oversize_refused(self):
        (self.bundle / "stream.bin").unlink()
        os.mkfifo(self.bundle / "stream.bin")
        self.rejected("stream.bin is not a regular file")
        (self.bundle / "stream.bin").unlink()
        self.write(b"0" * ((1 << 20) + 1), b"")
        self.rejected("load.hex exceeds its size limit")

    def test_malformed_content_not_echoed(self):
        self.write(b"root:$6$secret 00000000\n", b"")
        with self.assertRaises(runner.Rejected) as caught:
            runner.read_bundle(str(self.bundle))
        self.assertNotIn("secret", str(caught.exception))

    def test_address_and_identity_limits(self):
        self.write(b"20000000 00000001\n", b"")
        self.rejected("outside the 2.0 memory map")
        self.write(b"00000000 00000013\n", b"", target="fv1-asic-core")
        self.rejected("not for a locked 2.0 target")

    def test_receipt_name_is_a_plain_name(self):
        for name in ("../etc/ld.so.preload", "/etc/x.jsonl", "a/b.jsonl", "x.json", "x y.jsonl"):
            self.assertIsNone(runner.RECEIPT_NAME.fullmatch(name), name)
        self.assertTrue(runner.RECEIPT_NAME.fullmatch("board_sdk-1.jsonl"))


class FakeMMIO:
    """The board's AXI-Lite window: identity registers, an idle loader and an output FIFO that never fills."""
    def __init__(self, base, size):
        self.writes = []

    def read(self, reg):
        identity = dict(zip((runner.ID, runner.CAND, runner.PARAMS), runner.IDENTITY))
        return identity.get(reg, 0)

    def write(self, reg, value):
        self.writes.append((reg, value))


@unittest.skipIf(os.name != "posix", "uses fcntl, dir_fd and links")
class RunnerSessionTests(unittest.TestCase):
    """Lock contention and the run deadline (INT07/SDK07 review, low items), with a fake pynq."""
    def setUp(self):
        import types
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.bundle, self.bits, self.receipts = (self.root / name for name in ("bundle", "bits", "receipts"))
        for folder in (self.bundle, self.bits, self.receipts):
            folder.mkdir()
        load, stream = b"00000000 00000013\n", b"\x01\x00\x00\x00"
        (self.bundle / "load.hex").write_bytes(load)
        (self.bundle / "stream.bin").write_bytes(stream)
        (self.bundle / "manifest.json").write_text(json.dumps(
            {"target": runner.TARGET, "mode": "stream", "results": 1,
             "files_sha256": {"load.hex": sha256(load).hexdigest(), "stream.bin": sha256(stream).hexdigest()}}))
        hashes = {}
        for name in runner.BITSTREAM:
            (self.bits / name).write_bytes(name.encode())
            hashes[name] = sha256(name.encode()).hexdigest()
        self.mmio = []
        pynq, ps = types.ModuleType("pynq"), types.ModuleType("pynq.ps")
        pynq.Overlay = lambda path: None
        pynq.MMIO = lambda base, size: self.mmio.append(FakeMMIO(base, size)) or self.mmio[-1]
        ps.Clocks = types.SimpleNamespace(fclk0_mhz=75.0)
        self.saved = {name: getattr(runner, name) for name in
                      ("BITSTREAM", "BITSTREAM_DIR", "LOCK_PATH", "PRIVATE_DIR", "DEADLINE_S", "receipt_dir")}
        runner.BITSTREAM, runner.BITSTREAM_DIR = hashes, str(self.bits)
        self.lock_dir = self.root / "locks"
        runner.LOCK_PATH, runner.DEADLINE_S = str(self.lock_dir / "board.lock"), 0.2
        owner = patch.object(runner, "LOCK_OWNER_UID", os.geteuid())
        owner.start()
        self.addCleanup(owner.stop)
        runner.PRIVATE_DIR = str(self.root)
        runner.receipt_dir = lambda: runner.open_dir(str(self.receipts))
        self.modules = {name: sys.modules.get(name) for name in ("pynq", "pynq.ps")}
        sys.modules.update({"pynq": pynq, "pynq.ps": ps})

    def tearDown(self):
        for name, value in self.saved.items():
            setattr(runner, name, value)
        for name, module in self.modules.items():
            if module is None:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = module
        self.temp.cleanup()

    def run_main(self, receipt="r.jsonl"):
        import contextlib, io
        out = io.StringIO()
        argv = sys.argv
        sys.argv = ["fv2_board_run.py", str(self.bundle), receipt, "--program"]
        try:
            with contextlib.redirect_stdout(out):
                code = runner.main()
        finally:
            sys.argv = argv
        return code, out.getvalue()

    def test_held_lock_is_refused_without_a_receipt(self):
        import fcntl
        self.lock_dir.mkdir(mode=0o700)
        with open(runner.LOCK_PATH, "w") as other:
            fcntl.flock(other, fcntl.LOCK_EX | fcntl.LOCK_NB)
            code, out = self.run_main()
        self.assertEqual(code, 2)
        self.assertIn("board is busy", out)
        self.assertEqual(list(self.receipts.iterdir()), [])
        self.assertEqual(self.mmio, [])                         # the PL was never touched

    def test_linked_lock_is_refused(self):
        self.lock_dir.mkdir(mode=0o700)
        target = self.root / "elsewhere"
        target.write_text("")
        Path(runner.LOCK_PATH).symlink_to(target)
        code, out = self.run_main()
        self.assertEqual((code, "board lock cannot be opened" in out), (2, True))
        self.assertEqual(list(self.receipts.iterdir()), [])

    def test_lock_directory_is_created_private(self):
        self.assertEqual(self.run_main()[0], 1)                 # the run reaches the deadline
        info = self.lock_dir.stat()
        self.assertEqual(stat.S_IMODE(info.st_mode), 0o700)
        self.assertEqual(info.st_uid, os.geteuid())

    def assert_lock_directory_refused(self):
        code, out = self.run_main()
        self.assertEqual(code, 2)
        self.assertIn("board lock cannot be opened", out)
        self.assertFalse(Path(runner.LOCK_PATH).exists())
        self.assertEqual(list(self.receipts.iterdir()), [])
        self.assertEqual(self.mmio, [])

    def test_lock_directory_with_wrong_mode_is_refused(self):
        self.lock_dir.mkdir(mode=0o700)
        self.lock_dir.chmod(0o750)
        self.assert_lock_directory_refused()
        self.assertEqual(stat.S_IMODE(self.lock_dir.stat().st_mode), 0o750)

    def test_linked_lock_directory_is_refused(self):
        target = self.root / "elsewhere"
        target.mkdir(mode=0o700)
        self.lock_dir.symlink_to(target, target_is_directory=True)
        self.assert_lock_directory_refused()
        self.assertEqual(list(target.iterdir()), [])

    def test_lock_directory_with_wrong_owner_is_refused(self):
        self.lock_dir.mkdir(mode=0o700)
        with patch.object(runner, "LOCK_OWNER_UID", os.geteuid() + 1):
            self.assert_lock_directory_refused()

    def test_lock_is_released_after_a_run(self):
        self.assertEqual(self.run_main("a.jsonl")[0], 1)       # each run reaches the board (deadline here)
        code, out = self.run_main("b.jsonl")
        self.assertEqual(code, 1)
        self.assertNotIn("busy", out)

    def test_deadline_stops_the_run_and_leaves_the_soc_in_reset(self):
        code, out = self.run_main()
        self.assertEqual(code, 1)
        events = [json.loads(line) for line in (self.receipts / "r.jsonl").read_text().splitlines()]
        self.assertEqual([event["event"] for event in events], ["begin", "identity", "end"])
        self.assertFalse(events[-1]["ok"])
        self.assertTrue(events[-1]["error"].startswith("deadline after 0 results"))
        writes = self.mmio[0].writes
        self.assertEqual(writes[-1], (runner.CTRL, 0))          # held in reset at the end
        self.assertIn((runner.CTRL, 1), writes)                 # the SoC was released for the boot


if __name__ == "__main__":
    unittest.main()
