"""Independently verify Scenario A's returned physical board JSONL."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
from uuid import uuid4
import zlib

from run_rtl import ROOT, sha


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("raw", type=Path)
    cli.add_argument("--telemetry", action="store_true")
    args = cli.parse_args()
    source = ("k8-k4-sdk-boot-20261207T061029Z-17bf27e4" if args.telemetry
              else "k8-k4-sdk-boot-20261207T060253Z-448148d7")
    frozen = ROOT / "evidence" / source
    variant = "telemetry" if args.telemetry else "execution"
    manifest = json.loads((ROOT / ".tooling" / f"K4_75-scenario-a-{variant}" / "manifest.json").read_bytes())
    sim = (frozen / "receipt.json").read_bytes()
    raw = args.raw.read_bytes()
    if not raw or len(raw) > 65536:
        raise ValueError("unexpected board receipt size")
    events = [json.loads(line) for line in raw.splitlines()]
    boot_events = ["fifo", "boot"] * 2 if args.telemetry else ["boot", "boot"]
    if [event["event"] for event in events] != ["begin", "identity", *boot_events, "end"]:
        raise ValueError("incomplete board receipt")
    begin, identity, *results, finished = events
    first, second = [row for row in results if row["event"] == "boot"]
    if (sha(sim) != manifest["rtl_receipt_sha256"] or begin["hashes"] != manifest["files_sha256"]
            or begin["words"] != len((frozen / "sdk.hex").read_bytes().splitlines())
            or (identity["id"], identity["candidate"]) != (0xF2B00100, 4)
            or abs(identity["clock_mhz"] - 76.92308) > 0.05 or finished["ok"] is not True):
        raise ValueError("board identity, image, clock or completion differs")
    timestamps = [datetime.fromisoformat(row["utc"]) for row in events]
    if any(stamp.tzinfo is None for stamp in timestamps) or timestamps != sorted(timestamps):
        raise ValueError("unordered or unzoned timestamp")
    for number, boot in enumerate((first, second)):
        if boot["boot"] != number or boot["status"] != (0x00090109 if args.telemetry else 0x00090101) or boot["pstat"] != 1:
            raise ValueError("unexpected physical boot terminal state")
    fifo = [row for row in results if row["event"] == "fifo"]
    if args.telemetry:
        words = [0x04030201, 0x0403FEFF, 14, 2]
        crc = zlib.crc32(b"".join(word.to_bytes(4, "little") for word in words))
        for index, sample in enumerate(fifo):
            ticks, observed = zip(*sample["entries"], strict=True)
            if (sample["boot"] != index or list(observed) != words or sample["crc"] != crc
                    or not all(first < second for first, second in zip(ticks, ticks[1:]))):
                raise ValueError("FIFO words, clock stamps or CRC differ from the Scenario A oracle")
    run = datetime.now(timezone.utc).strftime("k8-k4-physical-a-%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    output = ROOT / "evidence" / run
    output.mkdir()
    (output / "physical.jsonl").write_bytes(raw)
    report = {"run_id": run, "exit": 0, "evidence_level": "BOARD_MEASURED", "scope": manifest["test"],
              "upstream_commit": manifest["upstream_commit"], "rtl_receipt_sha256": sha(sim),
              "board": identity, "boots": [first, second], "files_sha256": {"physical.jsonl": sha(raw)}}
    if fifo:
        report["fifo"] = fifo
    (output / "receipt.json").write_text(json.dumps(report, indent=2) + "\n", encoding="ascii", newline="\n")
    print(run)


if __name__ == "__main__":
    main()
