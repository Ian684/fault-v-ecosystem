"""Allowlisted workspace folders: list and snapshot top-level C sources safely."""
from hashlib import sha256
import os
import re
import stat

WORKSPACE_SOURCE = re.compile(r"[A-Za-z0-9_-]{1,64}\.c")
WORKSPACE_SOURCE_LIMIT = 64 * 1024
REPARSE_POINT = 0x400


def _regular(info):
    return (stat.S_ISREG(info.st_mode) and not stat.S_ISLNK(info.st_mode)
            and not getattr(info, "st_file_attributes", 0) & REPARSE_POINT)


def workspace_sources(folder):
    """List top-level C files that are regular files inside the allowlisted folder."""
    sources = []
    for entry in sorted(os.scandir(folder), key=lambda item: item.name):
        if WORKSPACE_SOURCE.fullmatch(entry.name):
            info = entry.stat(follow_symlinks=False)
            if _regular(info) and info.st_size <= WORKSPACE_SOURCE_LIMIT:
                sources.append({"name": entry.name, "bytes": info.st_size})
    return sources


def workspace_snapshot(folder, name):
    """Read one listed C file, refusing links, escapes and oversize files."""
    if not WORKSPACE_SOURCE.fullmatch(name):
        raise ValueError("source name is not allowed")
    path = folder / name
    info = path.lstat()
    if not _regular(info):
        raise ValueError("source is not a regular file")
    if path.resolve(strict=True).parent != folder or info.st_size > WORKSPACE_SOURCE_LIMIT:
        raise ValueError("source is outside the workspace or too large")
    raw = path.read_bytes()
    if len(raw) > WORKSPACE_SOURCE_LIMIT:
        raise ValueError("source is too large")
    return {"name": name, "bytes": raw, "sha256": sha256(raw).hexdigest()}
