"""Create and verify a local source-only review archive from an exact Git commit."""
import argparse
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import re
import subprocess
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[2]
SCOPE = (".gitattributes", ".gitignore", "AGENTS.md", "ARCHITECTURE.md", "CHANGELOG.md", "COMPATIBILITY.md", "FINAL_REPORT.md", "LICENSE",
         "LIMITATIONS.md", "README.md", "RELEASE_NOTES.md", "STATUS.md", "STATUS_ARCHIVE_2026-12.md", "contracts", "docs", "examples",
         "fv.py", "packages", "pyproject.toml", "setup.py", "tests", ".github")


def git(*args, stdin=b""):
    return subprocess.run(["git", "-C", str(ROOT), *args], input=stdin, capture_output=True, check=True).stdout


def contents(blobs):
    """The bytes of each blob, all read through one Git process."""
    stream = BytesIO(git("cat-file", "--batch", stdin="".join(blob + "\n" for blob in blobs).encode("ascii")))
    for blob in blobs:
        header = stream.readline().split()
        if header[:2] != [blob.encode("ascii"), b"blob"]:
            raise ValueError(f"Git did not return blob {blob}")
        yield stream.read(int(header[2]))
        stream.read(1)  # the line end after each object


def digest(raw):
    return sha256(raw).hexdigest()


def verify(raw, expected):
    with ZipFile(BytesIO(raw)) as archive:
        names = archive.namelist()
        if len(names) != len(set(names)) or set(names) != set(expected) | {"source-manifest.json"}:
            raise ValueError("source archive file set differs from the Git inventory")
        manifest = json.loads(archive.read("source-manifest.json"))
        if manifest["files_sha256"] != expected:
            raise ValueError("source archive manifest differs from the Git inventory")
        for name, wanted in expected.items():
            if digest(archive.read(name)) != wanted:
                raise ValueError(f"source archive digest mismatch: {name}")


def build(commit):
    if not re.fullmatch(r"[0-9a-f]{40}", commit) or git("cat-file", "-t", commit) != b"commit\n":
        raise ValueError("an exact local Git commit SHA is required")
    tree_paths = git("ls-tree", "-r", "-z", commit, "--", *SCOPE).split(b"\0")[:-1]
    expected = {}
    for entry in tree_paths:
        metadata, filename = entry.split(b"\t", 1)
        mode, _, blob = metadata.split()
        if mode not in (b"100644", b"100755"):
            raise ValueError(f"source entry is not a regular file: {filename!r}")
        expected[filename.decode("utf-8")] = blob.decode("ascii")
    absent = [name for name in SCOPE if name not in expected and not any(path.startswith(name + "/") for path in expected)]
    if absent:
        raise ValueError(f"commit lacks files of the archive scope: {', '.join(absent)}")
    if "contracts/target.lock.json" not in expected:
        raise ValueError("commit lacks the target lock")

    def add(archive, name, raw):
        entry = ZipInfo(name)
        entry.external_attr = 0o100644 << 16
        archive.writestr(entry, raw, compress_type=ZIP_DEFLATED, compresslevel=6)

    buffer = BytesIO()
    hashes = {}
    with ZipFile(buffer, "w") as archive:
        for name, raw in zip(expected, contents(expected.values()), strict=True):
            hashes[name] = digest(raw)
            add(archive, name, raw)
        manifest = {"format": "fault-v-source-review/1", "source_commit": commit,
                    "scope": "Local source review. Evidence and dependencies are stored separately.",
                    "files_sha256": hashes}
        add(archive, "source-manifest.json", (json.dumps(manifest, indent=2) + "\n").encode())
    raw = buffer.getvalue()
    verify(raw, hashes)
    return raw, manifest


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--commit", required=True)
    cli.add_argument("--output", required=True, type=Path)
    args = cli.parse_args()
    payload, manifest = build(args.commit)
    with args.output.open("xb") as file:
        file.write(payload)
    if args.output.read_bytes() != payload:
        raise ValueError("saved archive did not match the verified archive")
    print(json.dumps({"archive_sha256": digest(payload), "source_commit": args.commit,
                      "files_verified": len(manifest["files_sha256"]), "archive_bytes": len(payload)}, indent=2))


if __name__ == "__main__":
    main()
