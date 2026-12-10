"""Device-side runner for the locked 2.0 board target fv2-pynq-k4_75 (PYNQ-Z2, K4_75).

Installed root-owned and run through one narrow sudo rule, so it trusts nothing in the bundle except data:
- Only the approved bitstream/HWH are loaded. They are copied into a root-only directory, hashed there against
  the digests below (from the locked manifest) and loaded from that copy, so a file swapped after the check
  cannot be programmed.
- Firmware is a list of (address, word) pairs, each inside IMEM, DMEM or the scratchpad of the 2.0 memory map,
  written through the board's AXI-Lite word loader while the SoC is held in reset. Only the 64 KiB AXI-Lite
  window of the payload is accessed.
- Two boots per run; the SoC is left in reset afterwards. Every event goes to a new JSONL receipt.

Bundle: manifest.json {"target", "mode": "halt"|"stream", "results", "files_sha256"} plus load.hex
("aaaaaaaa wwwwwwww" per line) and optional stream.bin (little-endian input words).
"""
import argparse
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import socket
import tempfile
import time

TARGET = "fv2-pynq-k4_75"
BITSTREAM = {"fv2.bit": "c7637854ee5887e1a43d6dafcbabd6dcff1b5d9d77621628370f24f5c45949bf",
             "fv2.hwh": "c3b4206e5c43b5faf366aae66001de7398297c6b532d413b645aa9bd959d3024"}
IDENTITY = (0xF2B00100, 4, 0x90083128)
REGIONS = ((0x00000000, 16384), (0x10000000, 16384), (0x10010000, 4096))
CTRL, STAT, ADDR, DATA, IN_DATA, IN_LEVEL = 0x00, 0x04, 0x08, 0x0C, 0x10, 0x14
OUT_TS, OUT_DATA, OUT_LEVEL, OUT_CRC, OUT_COUNT, IN_CONSUMED = 0x18, 0x1C, 0x20, 0x2C, 0x30, 0x34
PSTAT, ID, CAND, PARAMS = 0x38, 0x3C, 0x40, 0x44
MAX_LOADS, MAX_INPUTS, MAX_RESULTS, DEADLINE_S = 9216, 65536, 16384, 120


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def read_bundle(root):
    manifest = json.loads((root / "manifest.json").read_bytes()[:1 << 16])
    if manifest.get("target") != TARGET or manifest.get("mode") not in ("halt", "stream"):
        raise ValueError("bundle is not for the locked 2.0 target")
    files = manifest["files_sha256"]
    names = {"load.hex", *(["stream.bin"] if "stream.bin" in files else [])}
    if set(files) != names or any(digest(root / name) != files[name] for name in names):
        raise ValueError("bundle files differ from their manifest")
    loads = []
    for line in (root / "load.hex").read_text(encoding="ascii").splitlines():
        addr, word = (int(part, 16) for part in line.split())
        if addr & 3 or word >> 32 or not any(base <= addr < base + size for base, size in REGIONS):
            raise ValueError(f"load address outside the 2.0 memory map: {addr:#x}")
        loads.append((addr, word))
    stream = (root / "stream.bin").read_bytes() if "stream.bin" in names else b""
    results = manifest["results"]
    if (not 1 <= len(loads) <= MAX_LOADS or len(stream) % 4 or len(stream) // 4 > MAX_INPUTS
            or type(results) is not int or not 0 <= results <= MAX_RESULTS
            or (manifest["mode"] == "stream" and not results)):
        raise ValueError("bundle sizes outside runner limits")
    inputs = [int.from_bytes(stream[i:i + 4], "little") for i in range(0, len(stream), 4)]
    return manifest, loads, inputs


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("bundle", type=Path)
    cli.add_argument("receipt", type=Path)
    cli.add_argument("--bitstream-dir", type=Path, default=Path("/home/xilinx/fv2_target"))
    cli.add_argument("--check-only", action="store_true")
    cli.add_argument("--program", action="store_true")
    args = cli.parse_args()
    manifest, loads, inputs = read_bundle(args.bundle)
    if args.check_only:
        print(json.dumps({"loads": len(loads), "inputs": len(inputs), "results": manifest["results"]}))
        return 0
    if not args.program:
        cli.error("--program explicitly authorizes loading the approved 2.0 overlay")
    import fcntl
    from pynq import MMIO, Overlay
    from pynq.ps import Clocks
    with open("/run/lock/fault-v-board.lock", "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        # Root may only create a new, non-link receipt inside the board user's home.
        receipt = args.receipt.parent.resolve() / args.receipt.name
        if Path("/home/xilinx") not in receipt.parents:
            raise ValueError("receipt must be inside /home/xilinx")
        descriptor = os.open(receipt, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o644)
        with os.fdopen(descriptor, "w", encoding="ascii", buffering=1) as output:
            def log(event, **values):
                output.write(json.dumps({"event": event, "utc": datetime.now(timezone.utc).isoformat(), **values}) + "\n")

            log("begin", host=socket.gethostname(), target=TARGET, mode=manifest["mode"], loads=len(loads),
                inputs=len(inputs), results=manifest["results"], files_sha256=manifest["files_sha256"])
            mmio, identified = None, False
            private = tempfile.mkdtemp(prefix="fv2-", dir="/run")
            try:
                os.chmod(private, 0o700)
                for name, wanted in BITSTREAM.items():
                    copy = Path(private) / name
                    shutil.copyfile(args.bitstream_dir / name, copy)
                    if digest(copy) != wanted:
                        raise ValueError(f"{name} differs from the locked manifest")
                Overlay(str(Path(private) / "fv2.bit"))
                mmio = MMIO(0x43C00000, 0x10000)
                found = tuple(int(mmio.read(reg)) for reg in (ID, CAND, PARAMS))
                log("identity", id=found[0], candidate=found[1], params=found[2], clock_mhz=float(Clocks.fclk0_mhz),
                    bitstream_sha256=BITSTREAM)
                if found != IDENTITY:
                    raise ValueError("unexpected PL identity")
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
                                raise ValueError(f"boot write {addr:#x} rejected or timed out")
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
                            raise ValueError(f"run failed with STAT {status:#x}")
                        if time.monotonic() - start >= DEADLINE_S:
                            raise ValueError(f"deadline after {len(entries)} results, STAT {status:#x}")
                        done = len(entries) >= manifest["results"]
                        if (manifest["mode"] == "stream" and done) or (manifest["mode"] == "halt" and status & 1 and done):
                            break
                    log("boot", boot=boot, status=status, pstat=int(mmio.read(PSTAT)), entries=entries,
                        crc=int(mmio.read(OUT_CRC)), count=int(mmio.read(OUT_COUNT)), pushed=sent,
                        consumed=int(mmio.read(IN_CONSUMED)), seconds=round(time.monotonic() - start, 3))
                    mmio.write(CTRL, 2)
            except Exception as error:
                log("end", ok=False, error=str(error))
                return 1
            finally:
                shutil.rmtree(private, ignore_errors=True)
                if identified:
                    mmio.write(CTRL, 0)
            log("end", ok=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
