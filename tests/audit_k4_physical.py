"""Independently verify returned K4 physical board JSONL."""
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
    mode = cli.add_mutually_exclusive_group()
    mode.add_argument("--telemetry", action="store_true")
    mode.add_argument("--cooperative", action="store_true")
    mode.add_argument("--recovery", action="store_true")
    mode.add_argument("--model", choices=("pu3_gap", "kws10_primary_flat"))
    args = cli.parse_args()
    model_bundles = {"pu3_gap": "K4_75-scenario-b-pu3-gap", "kws10_primary_flat": "K4_75-scenario-b-speech-flat"}
    if args.recovery:
        bundle = "K4_75-scenario-c-recovery"
    elif args.cooperative:
        bundle = "K4_75-scenario-c"
    elif args.model:
        bundle = model_bundles[args.model]
    else:
        variant = "telemetry" if args.telemetry else "execution"
        bundle = f"K4_75-scenario-a-{variant}"
    # Tracked copies of the deploy-bundle manifests (the bundles themselves stay
    # under the ignored .tooling/), so the audit runs from a clean checkout.
    manifest = json.loads((ROOT / "tests/k4_bundle_manifests" / f"{bundle}.json").read_bytes())
    frozen = ROOT / "evidence" / manifest["rtl_receipt"]
    sim = (frozen / "receipt.json").read_bytes()
    raw = args.raw.read_bytes()
    if not raw or len(raw) > 65536:
        raise ValueError("unexpected board receipt size")
    events = [json.loads(line) for line in raw.splitlines()]
    records_fifo = args.telemetry or args.model or args.cooperative or args.recovery
    per_boot = ["input", "fifo", "boot"] if args.model else (["fifo", "boot"] if records_fifo else ["boot"])
    boot_events = per_boot * 2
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
        if boot["boot"] != number or boot["status"] != (0x00090109 if records_fifo else 0x00090101) or boot["pstat"] != 1:
            raise ValueError("unexpected physical boot terminal state")
    fifo = [row for row in results if row["event"] == "fifo"]
    if records_fifo:
        if args.model:
            rtl = json.loads(sim)
            if rtl["exit"] or rtl["model"] != args.model:
                raise ValueError("wrong independent model RTL receipt")
            words = [int(word, 16) for boot, _, _, word in rtl["telemetry"] if boot == "0"]
            count = (rtl["stream_payload_bytes"] + 3) // 4
            for index, sample in enumerate(row for row in results if row["event"] == "input"):
                if (sample["boot"], sample["pushed"], sample["consumed"]) != (index, count, count):
                    raise ValueError("board input count differs from the RTL model receipt")
        elif args.recovery:
            rtl = json.loads(sim)
            words = [256, 10]
            if rtl["exit"] or rtl["scenario"] != "C-recovery" or rtl["expected_counts"] != words:
                raise ValueError("incorrect recovery RTL receipt")
        elif args.cooperative:
            rtl = json.loads(sim)
            if rtl["exit"] or rtl["scenario"] != "C" or rtl["models_sha256"] != manifest["models_sha256"]:
                raise ValueError("incorrect cooperative RTL source")
            words = rtl["expected_counts"]
            if words != [8, 12, 128, 128, 1024]:
                raise ValueError("cooperative workload counters changed")
        else:
            words = [0x04030201, 0x0403FEFF, 14, 2]
        crc = zlib.crc32(b"".join(word.to_bytes(4, "little") for word in words))
        for index, sample in enumerate(fifo):
            ticks, observed = zip(*sample["entries"], strict=True)
            if (sample["boot"] != index or list(observed) != words or sample["crc"] != crc
                    or not all(first < second for first, second in zip(ticks, ticks[1:]))):
                raise ValueError("FIFO words, clock stamps or CRC differ from the Scenario A oracle")
    scenario = "c" if args.cooperative or args.recovery else ("b" if args.model else "a")
    run = datetime.now(timezone.utc).strftime(f"k8-k4-physical-{scenario}-%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    output = ROOT / "evidence" / run
    output.mkdir()
    (output / "physical.jsonl").write_bytes(raw)
    report = {"run_id": run, "exit": 0, "evidence_level": "BOARD_MEASURED", "scope": manifest["test"],
              "upstream_commit": manifest["upstream_commit"], "rtl_receipt_sha256": sha(sim),
              "board": identity, "boots": [first, second], "files_sha256": {"physical.jsonl": sha(raw)}}
    if fifo:
        report["fifo"] = fifo
    if args.cooperative:
        report.update(models_sha256=manifest["models_sha256"], workload_counts=words)
    if args.model:
        report.update(model=args.model, model_sha256=manifest["model_sha256"], input_sha256=manifest["input_sha256"])
    (output / "receipt.json").write_text(json.dumps(report, indent=2) + "\n", encoding="ascii", newline="\n")
    print(run)


if __name__ == "__main__":
    main()
