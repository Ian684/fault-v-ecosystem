"""Device-runner input handling (REL02 delta review D1-D3). POSIX only: run under WSL/Linux.

The runner is executed as root through one sudo rule, so every bundle read must be a single bounded read of a
regular file by fixed name, never through a link, and refusals must not echo caller paths or file content.
"""
from hashlib import sha256
import importlib.util
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest

RUNNER = Path(__file__).resolve().parents[1] / "packages/fault-sdk/v2_board_run.py"
spec = importlib.util.spec_from_file_location("v2_board_run", RUNNER)
runner = importlib.util.module_from_spec(spec)
spec.loader.exec_module(runner)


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
        self.rejected("not for the locked 2.0 target")

    def test_receipt_name_is_a_plain_name(self):
        for name in ("../etc/ld.so.preload", "/etc/x.jsonl", "a/b.jsonl", "x.json", "x y.jsonl"):
            self.assertIsNone(runner.RECEIPT_NAME.fullmatch(name), name)
        self.assertTrue(runner.RECEIPT_NAME.fullmatch("board_sdk-1.jsonl"))


if __name__ == "__main__":
    unittest.main()
