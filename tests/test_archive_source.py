"""Source review archive: exactly the committed bytes of the release scope, and nothing else is accepted."""
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest import mock
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "packages/fault-lab"))
import archive_source  # noqa: E402

FOLDERS = (".github", "contracts", "docs", "examples", "packages", "tests")
IDENTITY = {f"GIT_{role}_{key}": value for role in ("AUTHOR", "COMMITTER") for key, value in
            (("NAME", "t"), ("EMAIL", "t@example.invalid"), ("DATE", "2026-01-01T00:00:00Z"))}


class ArchiveTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        for patch in (mock.patch.object(archive_source, "ROOT", self.root), mock.patch.dict(os.environ, IDENTITY)):
            patch.start()
            self.addCleanup(patch.stop)
        self.git("init", "-q")
        self.git("config", "core.autocrlf", "false")
        self.git("config", "core.fileMode", "false")
        # Bytes that a careless reader of the batch output would split or change.
        self.files = {name: f"# {name}\n".encode() for name in archive_source.SCOPE if name not in FOLDERS}
        self.files |= {f"{folder}/a.txt": b"line\r\nno end" for folder in FOLDERS}
        self.files |= {"contracts/target.lock.json": b"", "docs/\u4e2d.bin": bytes(range(256)) * 3, "docs/same.txt": b"line\r\nno end"}
        self.files["packages/blob.txt"] = b"0" * 40 + b" blob 3\nabc\n"
        for name, raw in {**self.files, "evidence/run/receipt.json": b"{}"}.items():
            (self.root / name).parent.mkdir(parents=True, exist_ok=True)
            (self.root / name).write_bytes(raw)

    def git(self, *args, **options):
        return subprocess.run(["git", "-C", str(self.root), *args], capture_output=True, check=True, **options).stdout

    def commit(self):
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "state")
        return self.git("rev-parse", "HEAD").decode().strip()

    def test_archive_has_the_committed_bytes_of_the_scope(self):
        self.git("add", "-A")
        self.git("update-index", "--chmod=+x", "fv.py")
        commit = self.commit()
        self.assertIn(b"100755 blob", self.git("ls-tree", commit, "fv.py"))
        (self.root / "fv.py").write_bytes(b"changed after the commit")
        raw, manifest = archive_source.build(commit)
        with ZipFile(BytesIO(raw)) as archive:
            stored = {name: archive.read(name) for name in archive.namelist()}
        self.assertEqual(json.loads(stored.pop("source-manifest.json")), manifest)
        self.assertEqual(stored, self.files)
        self.assertEqual(manifest["files_sha256"], {name: sha256(data).hexdigest() for name, data in self.files.items()})
        self.assertEqual((manifest["source_commit"], archive_source.build(commit)[0]), (commit, raw))

    def test_command_writes_a_new_file_only(self):
        output = self.root / "source.zip"
        with mock.patch.object(sys, "argv", ["archive_source.py", "--commit", self.commit(), "--output", str(output)]), \
                mock.patch("builtins.print") as report:
            archive_source.main()
            self.assertEqual(json.loads(report.call_args[0][0])["archive_sha256"], sha256(output.read_bytes()).hexdigest())
            with self.assertRaises(FileExistsError):
                archive_source.main()
            output.unlink()
            with mock.patch.object(Path, "read_bytes", lambda _: b""), self.assertRaisesRegex(ValueError, "did not match"):
                archive_source.main()

    def test_refuses_what_is_not_one_exact_commit_with_the_whole_scope(self):
        commit = self.commit()
        tree = self.git("rev-parse", "HEAD^{tree}").decode().strip()
        for name in ("HEAD", commit[:12], commit.upper(), tree):
            with self.assertRaisesRegex(ValueError, "an exact local Git commit SHA is required"):
                archive_source.build(name)
        (self.root / "LICENSE").unlink()
        with self.assertRaisesRegex(ValueError, "commit lacks files of the archive scope: LICENSE$"):
            archive_source.build(self.commit())
        (self.root / "LICENSE").write_bytes(b"x")
        (self.root / "contracts/target.lock.json").unlink()
        with self.assertRaisesRegex(ValueError, "lacks the target lock"):
            archive_source.build(self.commit())

    def test_refuses_links_and_submodules(self):
        commit = self.commit()
        blob = self.git("hash-object", "-w", "--stdin", input=b"fv.py").decode().strip()
        for mode, ident in (("120000", blob), ("160000", commit)):
            self.git("update-index", "--add", "--cacheinfo", f"{mode},{ident},docs/entry")
            self.git("commit", "-q", "-m", "special entry")
            with self.assertRaisesRegex(ValueError, "not a regular file"):
                archive_source.build(self.git("rev-parse", "HEAD").decode().strip())

    def test_refuses_a_wrong_object_from_git(self):
        with mock.patch.object(archive_source, "git", lambda *_, **__: b"0" * 40 + b" missing\n"):
            with self.assertRaisesRegex(ValueError, "did not return blob"):
                list(archive_source.contents(["0" * 40]))

    def test_verify_refuses_every_change_of_the_archive(self):
        files = {"a": b"1", "b": b"2"}
        wanted = {name: sha256(raw).hexdigest() for name, raw in files.items()}

        def pack(entries, manifest=wanted, repeat=False):
            buffer = BytesIO()
            with ZipFile(buffer, "w") as archive, mock.patch("warnings.warn"):
                for name, raw in [*entries.items(), ("source-manifest.json", json.dumps({"files_sha256": manifest}).encode())]:
                    archive.writestr(name, raw)
                if repeat:
                    archive.writestr("a", b"1")
            return buffer.getvalue()

        archive_source.verify(pack(files), wanted)
        for raw, reason in ((pack({"a": b"1"}), "file set differs"), (pack({**files, "c": b"3"}), "file set differs"),
                            (pack(files, repeat=True), "file set differs"),
                            (pack(files, {**wanted, "b": wanted["a"]}), "manifest differs"),
                            (pack({**files, "b": b"3"}), "digest mismatch: b")):
            with self.assertRaisesRegex(ValueError, reason):
                archive_source.verify(raw, wanted)


if __name__ == "__main__":
    unittest.main()
