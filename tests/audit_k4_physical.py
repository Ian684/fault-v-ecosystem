"""Independently verify Scenario A's returned physical board JSONL."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
from uuid import uuid4

from run_rtl import ROOT, sha


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("raw", type=Path)
    args = cli.parse_args()
    frozen = ROOT / "evidence/k8-k4-sdk-boot-20261207T060253Z-448148d7"
    manifest = json.loads((ROOT / ".tooling/K4_75-scenario-a-execution/manifest.json").read_bytes())
    sim = (frozen / "receipt.json").read_bytes()
    raw = args.raw.read_bytes()
    if not raw or len(raw) > 65536:
        raise ValueError("unexpected board receipt size")
    events = [json.loads(line) for line in raw.splitlines()]
    if [event["event"] for event in events] != ["begin", "identity", "boot", "boot", "end"]:
        raise ValueError("incomplete board receipt")
    begin, identity, first, second, finished = events
    if (sha(sim) != manifest["rtl_receipt_sha256"] or begin["hashes"] != manifest["files_sha256"]
            or begin["words"] != len((frozen / "sdk.hex").read_bytes().splitlines())
            or (identity["id"], identity["candidate"]) != (0xF2B00100, 4)
            or abs(identity["clock_mhz"] - 76.92308) > 0.05 or finished["ok"] is not True):
        raise ValueError("board identity, image, clock or completion differs")
    timestamps = [datetime.fromisoformat(row["utc"]) for row in events]
    if any(stamp.tzinfo is None for stamp in timestamps) or timestamps != sorted(timestamps):
        raise ValueError("unordered or unzoned timestamp")
    for number, boot in enumerate((first, second)):
        if boot["boot"] != number or boot["status"] != 0x00090101 or boot["pstat"] != 1:
            raise ValueError("unexpected physical boot terminal state")
    run = datetime.now(timezone.utc).strftime("k8-k4-physical-a-%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    output = ROOT / "evidence" / run
    output.mkdir()
    (output / "physical.jsonl").write_bytes(raw)
    report = {"run_id": run, "exit": 0, "evidence_level": "BOARD_MEASURED", "scope": manifest["test"],
              "upstream_commit": manifest["upstream_commit"], "rtl_receipt_sha256": sha(sim),
              "board": identity, "boots": [first, second], "files_sha256": {"physical.jsonl": sha(raw)}}
    (output / "receipt.json").write_text(json.dumps(report, indent=2) + "\n", encoding="ascii", newline="\n")
    print(run)


if __name__ == "__main__":
    main()
