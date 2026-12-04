"""Compare matched first-boot kernel timing from two archived native v1 runs."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
from uuid import uuid4

from run_rtl import ROOT, sha


def load(path):
    raw = path.read_bytes()
    receipt = json.loads(raw)
    if "replayed_rtl_run" in receipt:
        original = ROOT / "evidence" / receipt["replayed_rtl_run"] / "receipt.json"
        if sha(original.read_bytes()) != receipt["original_receipt_sha256"]:
            raise ValueError("original RTL receipt differs from the replayed hash")
        log = original.with_name("rtl-xsim.stdout").read_bytes()
        expected = receipt["original_rtl_stdout_sha256"]
    else:
        log = path.with_name("rtl-xsim.stdout").read_bytes()
        expected = receipt["files_sha256"]["rtl-xsim.stdout"]
    if sha(log) != expected:
        raise ValueError("archived timing log hash differs from the receipt")
    records = [line.split() for line in log.decode().splitlines() if line.startswith("FV_")]
    if records[0] != ["FV_BAD_CRC"]:
        raise ValueError("missing initial CRC rejection")
    start, end = [tuple(map(int, fields[2:])) for fields in records if fields[:2] == ["FV_TIMING", "0"]]
    finish, = [fields[2:] for fields in records if fields[:2] == ["FV_FINAL", "0"]]
    uart, = [int(fields[2], 16) for fields in records if fields[:2] == ["FV_UART", "0"]]
    status, _pc, address, gpio = (int(field, 16) for field in finish[:4])
    cycles = end[1] - start[1]
    if ((start[0], end[0]) != (1, 2) or cycles <= 0 or (status, address, gpio, uart) != (0x1205, 0, 7, ord("N"))
            or int(finish[-1]) != receipt["sim_retires"]):
        raise ValueError("first boot timing or terminal observables are invalid")
    return receipt, {"run_id": receipt["run_id"], "receipt_sha256": sha(raw), "first_boot_cycles": cycles,
                     "retirements": int(finish[-1]), "run_exit": receipt["exit"]}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("baseline", type=Path)
    cli.add_argument("candidate", type=Path)
    args = cli.parse_args()
    baseline, first = load(args.baseline)
    candidate, second = load(args.candidate)
    if candidate["exit"]:
        raise ValueError("candidate RTL comparison did not complete")
    keys = ("model", "model_sha256", "input_sha256", "hardware_commit", "contract_sha256",
            "expected_logits", "expected_class")
    if any(baseline[key] != candidate[key] for key in keys):
        raise ValueError("model, input, target or expected result differs between runs")
    after, before = second["first_boot_cycles"], first["first_boot_cycles"]
    run_id = datetime.now(timezone.utc).strftime("k3-cc-native-timing-%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    work = ROOT / "evidence" / run_id
    work.mkdir()
    receipt = {"run_id": run_id, "exit": 0,
               "scope": "First completed UART boot only. The original baseline runner timed out during its second boot.",
               "baseline": first, "candidate": second, "cycles_saved": before - after, "ratio": before / after}
    (work / "receipt.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps(receipt, indent=2))


if __name__ == "__main__":
    main()
