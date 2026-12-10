import os
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "packages/fault-studio"))
from workspace import WORKSPACE_SOURCE_LIMIT, workspace_snapshot, workspace_sources  # noqa: E402


class WorkspaceTest(unittest.TestCase):
    def setUp(self):
        self.scratch = tempfile.TemporaryDirectory()
        base = Path(self.scratch.name).resolve()
        self.folder = base / "ws"
        self.folder.mkdir()
        (self.folder / "main.c").write_bytes(b"int main(void) { return 1; }\n")
        (self.folder / "big.c").write_bytes(b" " * (WORKSPACE_SOURCE_LIMIT + 1))
        (self.folder / "notes.txt").write_bytes(b"text\n")
        (self.folder / "dir.c").mkdir()
        (base / "outside.c").write_bytes(b"int secret;\n")
        try:
            os.symlink(base / "outside.c", self.folder / "link.c")
            self.linked = True
        except OSError:
            self.linked = False

    def tearDown(self):
        self.scratch.cleanup()

    def test_listing_shows_only_regular_c_files_within_limit(self):
        self.assertEqual(workspace_sources(self.folder), [{"name": "main.c", "bytes": 29}])

    def test_snapshot_reads_listed_file(self):
        snapshot = workspace_snapshot(self.folder, "main.c")
        self.assertEqual(snapshot["bytes"], b"int main(void) { return 1; }\n")
        self.assertEqual(len(snapshot["sha256"]), 64)

    def test_snapshot_rejects_unsafe_requests(self):
        for name in ("big.c", "notes.txt", "dir.c", "outside.c", "../outside.c", "..\\outside.c", "missing.c"):
            with self.subTest(name=name), self.assertRaises((OSError, ValueError)):
                workspace_snapshot(self.folder, name)

    def test_snapshot_rejects_symbolic_link_to_outside_file(self):
        if not self.linked:
            self.skipTest("this host does not allow creating symbolic links")
        self.assertTrue((self.folder / "link.c").is_symlink())
        with self.assertRaises(ValueError):
            workspace_snapshot(self.folder, "link.c")


if __name__ == "__main__":
    unittest.main()
