"""Run an approved SDK firmware bundle on its pinned K4 PYNQ overlay."""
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
RECOVERY_ID = "k8-k4-sdk-boot-20261207T064614Z-a624433f"
RECOVERY_SHA = "0ee63502d5fed08c9b4e8b9b491984f9abc635fd8fc9e517f418b42300a85e35"
COOPERATIVE_ID = "k8-k4-sdk-boot-20261207T064324Z-9b47e883"
COOPERATIVE_SHA = "0a808cdb0d73bbba065b58d011e889223ab2996280243e80e43145232cd9d059"
MODELS = {
    "k8-k4-sdk-boot-20261207T062957Z-0403b9ae": ({'sdk.hex': 'a11fcc5d87b06cdb95fefff8e8cde006ef083e228b1d421e759aedbba4dcbde5', 'stream.bin': '20f6dee8b6cafa6d1fdeea31d26f290493ea1ec607c6fd44c1af21076c6ea6db'}, 12),
    "k8-k4-sdk-boot-20261207T062608Z-93459e5f": ({'sdk.hex': '045c824fefc006809c670d8fd261bb486bec4fc9b73128c6a79efaded0bf8646', 'stream.bin': '145f941b4db655162a51a52acb321cd6eb8954b31a8411cb43be761e0be254dc'}, 5),
}
EXPECTED = {
    "fv2.bit": "c7637854ee5887e1a43d6dafcbabd6dcff1b5d9d77621628370f24f5c45949bf",
    "fv2.hwh": "c3b4206e5c43b5faf366aae66001de7398297c6b532d413b645aa9bd959d3024",
    "sdk.hex": "be7de91b7326c338296bf584da959b599794de22ce1ab6b09827813bfd962406",
}


def bundle(root):
    manifest = json.loads((root / "manifest.json").read_bytes())
    model = MODELS.get(manifest["rtl_receipt"])
    telemetry = manifest["rtl_receipt"] == TELEMETRY_ID
    if model:
        payload_hashes, results = model
        wanted = {**EXPECTED, **payload_hashes}
    elif manifest["rtl_receipt"] == COOPERATIVE_ID:
        wanted, results = {**EXPECTED, "sdk.hex": COOPERATIVE_SHA}, 5
    elif manifest["rtl_receipt"] == RECOVERY_ID:
        wanted, results = {**EXPECTED, "sdk.hex": RECOVERY_SHA}, 2
    elif telemetry:
        wanted, results = {**EXPECTED, "sdk.hex": TELEMETRY_SHA}, 4
    elif manifest["rtl_receipt"] == "k8-k4-sdk-boot-20261207T060253Z-448148d7":
        wanted, results = EXPECTED, 0
    else:
        raise ValueError("unknown K4 bundle identity")
    paths = {name: root / name for name in wanted}
    hashes = {name: sha256(path.read_bytes()).hexdigest() for name, path in paths.items()}
    if hashes != manifest["files_sha256"] or hashes != wanted:
        raise ValueError("the bundle does not match the approved K4 test")
    stream = paths["stream.bin"].read_bytes() if model else b""
    if len(stream) % 4:
        raise ValueError("invalid FIFO input image")
    encoded = paths["sdk.hex"].read_text(encoding="ascii").splitlines()
    words = [int(line, 16) for line in encoded]
    if not 1 <= len(words) <= 4096 or any(len(line) != 8 for line in encoded):
        raise ValueError("invalid IMEM image")
    return paths["fv2.bit"], words, hashes, results, stream


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("bundle", type=Path)
    cli.add_argument("receipt", type=Path)
    cli.add_argument("--check-only", action="store_true")
    cli.add_argument("--program", action="store_true")
    args = cli.parse_args()
    bit, words, hashes, results, stream = bundle(args.bundle)
    if args.check_only:
        print(json.dumps({"verified_words": len(words), "hashes": hashes}))
        return 0
    if not args.program:
        cli.error("--program explicitly authorizes loading the temporary PL overlay")
    from struct import iter_unpack
    inputs = [word for word, in iter_unpack("<I", stream)]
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
                    deadline = time.monotonic() + (20 if inputs or results == 5 else 2)
                    sent = 0
                    while True:
                        if sent < len(inputs):
                            free = 512 - int(mmio.read(0x14))
                            added = inputs[sent:sent + min(free, 128)]
                            for word in added:
                                mmio.write(0x10, word)
                            sent += len(added)
                        status = int(mmio.read(STAT))
                        if status & 0xE0 or time.monotonic() >= deadline:
                            raise ValueError(f"run failed with STAT {status:#x}")
                        if status & 1:
                            break
                    result = int(mmio.read(PSTAT))
                    if inputs:
                        counts = tuple(int(mmio.read(reg)) for reg in (0x4C, 0x34))
                        log("input", boot=boot, pushed=counts[0], consumed=counts[1])
                        if counts != (len(inputs), len(inputs)):
                            raise ValueError("input FIFO count differs from the frozen stream")
                    if results:
                        count = int(mmio.read(0x20))
                        if count != results or int(mmio.read(0x30)) != results:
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
