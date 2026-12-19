"""Device-side runner for the locked 2.0 board targets fv2-pynq-k4_75 (K4_75) and fv2-pynq-h2t-k4_62 (PYNQ-Z2).

Installed root-owned and run through one narrow sudo rule, so it trusts nothing from the caller except data:
- The bundle's manifest names one of the two locked targets; its approved bitstream/HWH (own root-owned directory,
  own hashes from the target's locked manifest; both targets have the same PL identity registers) is the only one
  loaded for it (ADR 0043).
- Only the approved bitstream/HWH are loaded. Root reads them once from the root-owned BITSTREAM_DIR, checks
  their SHA-256 against the locked manifest, and programs a root-only copy of exactly those bytes.
- The bundle directory is only read: fixed file names, regular files only, never through a link, each in one
  bounded read; its manifest hashes are checked on the bytes that are then parsed.
- Firmware is a list of (address, word) pairs, each inside IMEM, DMEM or the scratchpad of the 2.0 memory map,
  written through the board's AXI-Lite word loader while the SoC is held in reset. Only the 64 KiB AXI-Lite
  window of the payload is accessed.
- The receipt is a new file with a plain name in the root-owned RECEIPT_DIR; the caller names no write path.
  Refusals print fixed text, never caller paths or file content.
- One run at a time: an exclusive, non-blocking lock in a root-only directory. The lock is a regular file opened
  without following a link; a held lock is refused with a fixed "board is busy" message.
- Two boots per run; the SoC is left in reset afterwards.

Bundle: manifest.json {"target", "mode": "halt"|"stream", "results", "files_sha256"} plus load.hex
("aaaaaaaa wwwwwwww" per line) and optional stream.bin (little-endian input words).
Install (owner): bitstream/HWH as root into /usr/local/share/fv2-board/{fv2.bit,fv2.hwh}; this file root-owned
at /usr/local/sbin/fv2_board_run.py; sudoers: xilinx ALL=(root) NOPASSWD: /usr/bin/python3 /usr/local/sbin/fv2_board_run.py *
"""
import argparse
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import shutil
import socket
import stat
import tempfile
import time

TARGET = "fv2-pynq-k4_75"
BITSTREAM = {"fv2.bit": "c7637854ee5887e1a43d6dafcbabd6dcff1b5d9d77621628370f24f5c45949bf",
             "fv2.hwh": "c3b4206e5c43b5faf366aae66001de7398297c6b532d413b645aa9bd959d3024"}
IDENTITY = (0xF2B00100, 4, 0x90083128)
# Second locked target (contracts/fv2-pynq-h2t-k4_62.target.json board.bitstream / board.hwh), installed beside it.
H2T_TARGET = "fv2-pynq-h2t-k4_62"
H2T_BITSTREAM = {"fv2.bit": "b261e2cc345f433e21514bdecbb09d6afe2451cbb36be7d43ab2135004cfeb2a",
                 "fv2.hwh": "8a826300e548ebe7374900283d20d867e82ae47601a665a8779ac60a02e49b5c"}
REGIONS = ((0x00000000, 16384), (0x10000000, 16384), (0x10010000, 4096))
CTRL, STAT, ADDR, DATA, IN_DATA, IN_LEVEL = 0x00, 0x04, 0x08, 0x0C, 0x10, 0x14
OUT_TS, OUT_DATA, OUT_LEVEL, OUT_CRC, OUT_COUNT, IN_CONSUMED = 0x18, 0x1C, 0x20, 0x2C, 0x30, 0x34
PSTAT, ID, CAND, PARAMS = 0x38, 0x3C, 0x40, 0x44
MAX_LOADS, MAX_INPUTS, MAX_RESULTS, DEADLINE_S = 9216, 65536, 16384, 120
# Root-owned locations; nothing the caller names is used as a path except the bundle directory, which is only
# read (by fixed file names, regular files only, never through a link) and never written.
BITSTREAM_DIR = "/usr/local/share/fv2-board"
H2T_BITSTREAM_DIR = "/usr/local/share/fv2-board/h2t"
RECEIPT_DIR = "/var/lib/fv2-board"
LOCK_PATH = "/run/fv2-board/lock"
LOCK_OWNER_UID = 0
PRIVATE_DIR = "/run"                               # root-only copy of the approved bitstream is made here
RECEIPT_NAME = re.compile(r"[A-Za-z0-9_-]{1,64}\.jsonl")
LIMITS = {"manifest.json": 1 << 16, "load.hex": 1 << 20, "stream.bin": 4 * MAX_INPUTS,
          "fv2.bit": 1 << 23, "fv2.hwh": 1 << 20}


def approved(target):
    """(root-owned directory, {file: sha256}) of the bitstream approved for a locked target."""
    if target == TARGET:
        return BITSTREAM_DIR, BITSTREAM
    if target == H2T_TARGET:
        return H2T_BITSTREAM_DIR, H2T_BITSTREAM
    raise Rejected("bundle is not for a locked 2.0 target")


class Rejected(Exception):
    """A refusal whose message is fixed text, never a caller-supplied path or file content."""


def open_dir(path):
    try:
        return os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    except OSError:
        raise Rejected("directory cannot be opened") from None


def read_file(directory, name):
    """Read one regular file once, without following a link and within its size limit."""
    try:
        handle = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
    except OSError:
        raise Rejected(f"{name} cannot be opened") from None
    try:
        if not stat.S_ISREG(os.fstat(handle).st_mode):
            raise Rejected(f"{name} is not a regular file")
        data = os.read(handle, LIMITS[name] + 1)
        while len(data) <= LIMITS[name]:
            more = os.read(handle, LIMITS[name] + 1 - len(data))
            if not more:
                break
            data += more
    finally:
        os.close(handle)
    if len(data) > LIMITS[name]:
        raise Rejected(f"{name} exceeds its size limit")
    return data


def read_bundle(path):
    directory = open_dir(path)
    try:
        try:
            manifest = json.loads(read_file(directory, "manifest.json"))
        except ValueError:
            raise Rejected("manifest.json is not JSON") from None
        if not isinstance(manifest, dict) or manifest.get("target") not in (TARGET, H2T_TARGET) or manifest.get("mode") not in ("halt", "stream"):
            raise Rejected("bundle is not for a locked 2.0 target")
        files = manifest.get("files_sha256")
        if not isinstance(files, dict) or set(files) not in ({"load.hex"}, {"load.hex", "stream.bin"}):
            raise Rejected("bundle file list is invalid")
        data = {name: read_file(directory, name) for name in files}
    finally:
        os.close(directory)
    if any(sha256(data[name]).hexdigest() != files[name] for name in files):
        raise Rejected("bundle files differ from their manifest")
    loads = []
    try:
        for line in data["load.hex"].decode("ascii").splitlines():
            addr, word = (int(part, 16) for part in line.split())
            loads.append((addr, word))
    except ValueError:
        raise Rejected("load.hex is malformed") from None
    for addr, word in loads:
        if addr & 3 or word >> 32 or not any(base <= addr < base + size for base, size in REGIONS):
            raise Rejected("load address outside the 2.0 memory map")
    stream = data.get("stream.bin", b"")
    results = manifest["results"]
    if (not 1 <= len(loads) <= MAX_LOADS or len(stream) % 4 or len(stream) // 4 > MAX_INPUTS
            or type(results) is not int or not 0 <= results <= MAX_RESULTS
            or (manifest["mode"] == "stream" and not results)):
        raise Rejected("bundle sizes outside runner limits")
    inputs = [int.from_bytes(stream[i:i + 4], "little") for i in range(0, len(stream), 4)]
    return manifest, loads, inputs


def acquire_lock(path=None):
    """Exclusive non-blocking board lock; the descriptor stays open (and the lock held) until the run ends."""
    import fcntl
    directory, name = os.path.split(path or LOCK_PATH)
    try:
        try:
            os.mkdir(directory, 0o700)
        except FileExistsError:
            pass
        lock_dir = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC)
        try:
            info = os.fstat(lock_dir)
            if info.st_uid != LOCK_OWNER_UID or stat.S_IMODE(info.st_mode) != 0o700:
                raise Rejected("board lock cannot be opened")
            handle = os.open(name, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_CLOEXEC, 0o644, dir_fd=lock_dir)
        finally:
            os.close(lock_dir)
    except OSError:
        raise Rejected("board lock cannot be opened") from None
    try:
        if not stat.S_ISREG(os.fstat(handle).st_mode):
            raise Rejected("board lock is not a regular file")
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        os.close(handle)
        raise Rejected("board is busy: another run holds the lock") from None
    except BaseException:
        os.close(handle)
        raise
    return handle


def receipt_dir():
    """The root-owned receipt directory, created if missing; refused if it is a link or not root's."""
    try:
        os.mkdir(RECEIPT_DIR, 0o755)
    except FileExistsError:
        pass
    info = os.lstat(RECEIPT_DIR)
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != 0 or info.st_mode & 0o022:
        raise Rejected("receipt directory is not a root-owned directory")
    return open_dir(RECEIPT_DIR)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("bundle")
    cli.add_argument("receipt", help=f"new receipt file name (no path), created in {RECEIPT_DIR}")
    cli.add_argument("--check-only", action="store_true")
    cli.add_argument("--program", action="store_true")
    args = cli.parse_args()
    try:
        return run(cli, args)
    except Rejected as error:
        print(f"fv2_board_run: rejected: {error}")
    except OSError:
        print("fv2_board_run: rejected: file access failed")
    return 2


def run(cli, args):
    if not RECEIPT_NAME.fullmatch(args.receipt):
        raise Rejected("receipt must be a plain *.jsonl file name")
    manifest, loads, inputs = read_bundle(args.bundle)
    if args.check_only:
        print(json.dumps({"loads": len(loads), "inputs": len(inputs), "results": manifest["results"]}))
        return 0
    if not args.program:
        cli.error("--program explicitly authorizes loading the approved 2.0 overlay")
    from pynq import MMIO, Overlay
    from pynq.ps import Clocks
    lock = acquire_lock()
    try:
        receipts = receipt_dir()
        try:
            descriptor = os.open(args.receipt, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o644,
                                 dir_fd=receipts)
        finally:
            os.close(receipts)
        with os.fdopen(descriptor, "w", encoding="ascii", buffering=1) as output:
            def log(event, **values):
                output.write(json.dumps({"event": event, "utc": datetime.now(timezone.utc).isoformat(), **values}) + "\n")

            bitstream_dir, bitstream = approved(manifest["target"])
            log("begin", host=socket.gethostname(), target=manifest["target"], mode=manifest["mode"], loads=len(loads),
                inputs=len(inputs), results=manifest["results"], files_sha256=manifest["files_sha256"])
            mmio, identified = None, False
            private = tempfile.mkdtemp(prefix="fv2-", dir=PRIVATE_DIR)
            try:
                os.chmod(private, 0o700)
                source = open_dir(bitstream_dir)
                try:
                    files = {name: read_file(source, name) for name in bitstream}
                finally:
                    os.close(source)
                for name, wanted in bitstream.items():
                    if sha256(files[name]).hexdigest() != wanted:
                        raise Rejected(f"{name} differs from the locked manifest")
                    # The hashed bytes themselves are written to the root-only copy that is programmed.
                    (Path(private) / name).write_bytes(files[name])
                Overlay(str(Path(private) / "fv2.bit"))
                mmio = MMIO(0x43C00000, 0x10000)
                found = tuple(int(mmio.read(reg)) for reg in (ID, CAND, PARAMS))
                log("identity", id=found[0], candidate=found[1], params=found[2], clock_mhz=float(Clocks.fclk0_mhz),
                    bitstream_sha256=bitstream)
                if found != IDENTITY:
                    raise Rejected("unexpected PL identity")
                identified = True
                for boot in range(2):
                    mmio.write(CTRL, 2)
                    for addr, word in loads:
                        mmio.write(ADDR, addr)
                        mmio.write(DATA, word)
                        deadline = time.monotonic() + 0.1
                        while True:
                            status = int(mmio.read(STAT))
                            if status & 0x80 or time.monotonic() >= deadline:
                                raise Rejected(f"boot write {addr:#x} rejected or timed out")
                            if not status & 2:
                                break
                    mmio.write(CTRL, 1)
                    start, sent, entries = time.monotonic(), 0, []
                    while True:
                        if sent < len(inputs):
                            free = 512 - int(mmio.read(IN_LEVEL))
                            for word in inputs[sent:sent + min(free, 128)]:
                                mmio.write(IN_DATA, word)
                                sent += 1
                        level = int(mmio.read(OUT_LEVEL))
                        for _ in range(min(level, manifest["results"] - len(entries))):
                            entries.append([int(mmio.read(OUT_TS)), int(mmio.read(OUT_DATA))])
                        status = int(mmio.read(STAT))
                        if status & 0xE0:
                            raise Rejected(f"run failed with STAT {status:#x}")
                        if time.monotonic() - start >= DEADLINE_S:
                            raise Rejected(f"deadline after {len(entries)} results, STAT {status:#x}")
                        done = len(entries) >= manifest["results"]
                        if (manifest["mode"] == "stream" and done) or (manifest["mode"] == "halt" and status & 1 and done):
                            break
                    log("boot", boot=boot, status=status, pstat=int(mmio.read(PSTAT)), entries=entries,
                        crc=int(mmio.read(OUT_CRC)), count=int(mmio.read(OUT_COUNT)), pushed=sent,
                        consumed=int(mmio.read(IN_CONSUMED)), seconds=round(time.monotonic() - start, 3))
                    mmio.write(CTRL, 2)
            except Rejected as error:
                log("end", ok=False, error=str(error))
                return 1
            except Exception as error:
                log("end", ok=False, error=type(error).__name__)
                return 1
            finally:
                # Hold the SoC in reset first: a cleanup error below must never leave it released.
                if identified:
                    mmio.write(CTRL, 0)
                shutil.rmtree(private, ignore_errors=True)
            log("end", ok=True)
    finally:
        os.close(lock)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
