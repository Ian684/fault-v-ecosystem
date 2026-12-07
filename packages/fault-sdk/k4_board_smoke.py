"""Run the approved Scenario A bundle on its pinned PYNQ overlay."""
import argparse
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import socket
import time

CTRL, STAT, ADDR, DATA = 0, 4, 8, 12
PSTAT, ID, CAND, PARAMS = 0x38, 0x3C, 0x40, 0x44
TELEMETRY_ID = "k8-k4-sdk-boot-20261207T061029Z-17bf27e4"
TELEMETRY_SHA = "31aee7f548c553adf960fc23dd89a9efc0fa64f0cbabb90b56f9320f474222c1"
EXPECTED = {
    "fv2.bit": "c7637854ee5887e1a43d6dafcbabd6dcff1b5d9d77621628370f24f5c45949bf",
    "fv2.hwh": "c3b4206e5c43b5faf366aae66001de7398297c6b532d413b645aa9bd959d3024",
    "sdk.hex": "be7de91b7326c338296bf584da959b599794de22ce1ab6b09827813bfd962406",
}


def bundle(root):
    manifest = json.loads((root / "manifest.json").read_bytes())
    paths = {name: root / name for name in EXPECTED}
    hashes = {name: sha256(path.read_bytes()).hexdigest() for name, path in paths.items()}
    telemetry = manifest["rtl_receipt"] == TELEMETRY_ID
    wanted = {**EXPECTED, "sdk.hex": TELEMETRY_SHA} if telemetry else EXPECTED
    if (hashes != manifest["files_sha256"] or hashes != wanted
            or manifest["rtl_receipt"] not in (TELEMETRY_ID, "k8-k4-sdk-boot-20261207T060253Z-448148d7")):
        raise ValueError("the bundle does not match the approved K4 test")
    encoded = paths["sdk.hex"].read_text(encoding="ascii").splitlines()
    words = [int(line, 16) for line in encoded]
    if not 1 <= len(words) <= 4096 or any(len(line) != 8 for line in encoded):
        raise ValueError("invalid IMEM image")
    return paths["fv2.bit"], words, hashes, telemetry


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("bundle", type=Path)
    cli.add_argument("receipt", type=Path)
    cli.add_argument("--check-only", action="store_true")
    cli.add_argument("--program", action="store_true")
    args = cli.parse_args()
    bit, words, hashes, telemetry = bundle(args.bundle)
    if args.check_only:
        print(json.dumps({"verified_words": len(words), "hashes": hashes}))
        return 0
    if not args.program:
        cli.error("--program explicitly authorizes loading the temporary PL overlay")
    import fcntl
    from pynq import MMIO, Overlay
    from pynq.ps import Clocks
    with open("/run/lock/fault-v-board.lock", "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with args.receipt.open("x", encoding="ascii", buffering=1) as output:
            def log(event, **values):
                row = {"event": event, "utc": datetime.now(timezone.utc).isoformat(), **values}
                output.write(json.dumps(row) + "\n")

            log("begin", host=socket.gethostname(), hashes=hashes, words=len(words))
            mmio = None
            identified = False
            try:
                Overlay(str(bit))
                mmio = MMIO(0x43C00000, 0x10000)
                identity, candidate, params = (int(mmio.read(reg)) for reg in (ID, CAND, PARAMS))
                log("identity", id=identity, candidate=candidate, params=params, clock_mhz=float(Clocks.fclk0_mhz))
                if (identity, candidate) != (0xF2B00100, 4):
                    raise ValueError("unexpected PL identity")
                identified = True
                for boot in range(2):
                    mmio.write(CTRL, 2)
                    for index, word in enumerate(words):
                        mmio.write(ADDR, 4 * index)
                        mmio.write(DATA, word)
                        deadline = time.monotonic() + 0.1
                        while True:
                            status = int(mmio.read(STAT))
                            if status & 0x80 or time.monotonic() >= deadline:
                                raise ValueError(f"boot word {index} rejected or timed out")
                            if not status & 2:
                                break
                    mmio.write(CTRL, 1)
                    deadline = time.monotonic() + 2
                    while True:
                        status = int(mmio.read(STAT))
                        if status & 0xE0 or time.monotonic() >= deadline:
                            raise ValueError(f"run failed with STAT {status:#x}")
                        if status & 1:
                            break
                    result = int(mmio.read(PSTAT))
                    if telemetry:
                        count = int(mmio.read(0x20))
                        if count != 4 or int(mmio.read(0x30)) != 4:
                            raise ValueError("unexpected output FIFO count")
                        crc = int(mmio.read(0x2C))
                        entries = [[int(mmio.read(0x18)), int(mmio.read(0x1C))] for _ in range(count)]
                        log("fifo", boot=boot, entries=entries, crc=crc)
                    log("boot", boot=boot, status=status, pstat=result)
                    if ((status >> 16) & 255, result) != (9, 1):
                        raise ValueError("unexpected terminal state")
            except Exception as error:
                log("end", ok=False, error=str(error))
                return 1
            finally:
                if identified:
                    mmio.write(CTRL, 0)
            log("end", ok=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
