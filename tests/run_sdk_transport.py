"""Verify offline SDK transport with the original Scenario A artifacts."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import sys
from uuid import uuid4

from run_rtl import ROOT, sha


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--scenario", required=True, type=Path)
    args = cli.parse_args()
    run_id = datetime.now(timezone.utc).strftime("k6-sdk-transport-%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    folder = ROOT / "evidence" / run_id
    folder.mkdir()
    receipt = {"run_id": run_id, "exit": 1, "scenario": args.scenario.name, "rejections": {}}

    def run(name, *arguments, rejection=None):
        command = [sys.executable, "-B", str(ROOT / "fv.py"), "board", *map(str, arguments)]
        attempt = subprocess.run(command, capture_output=True, timeout=30)
        (folder / (name + ".stdout")).write_bytes(attempt.stdout)
        (folder / (name + ".stderr")).write_bytes(attempt.stderr)
        if rejection:
            if attempt.returncode != 1 or rejection not in attempt.stderr.decode("utf-8", errors="replace"):
                raise ValueError(f"expected rejection not observed: {name}")
            receipt["rejections"][name] = rejection
            return None
        attempt.check_returncode()
        return json.loads(attempt.stdout)

    def ingest(name, *, log_path=None, report_path=None, report_hash=None, bundle_path=None,
               bundle_hash=None, rejection=None):
        return run(name, "ingest", *target, "--bundle", bundle_path or bundle,
                   "--manifest-sha256", bundle_hash or manifest_hash,
                   "--receipt", report_path or source_receipt, "--receipt-sha256", report_hash or source_hash,
                   "--raw-log", log_path or raw_log, rejection=rejection)

    try:
        target = ("--target", "fv1-asic-core")
        fixed = ("--target", "fv1-fpga-demo")
        normal = run("asic-capability", "capability", *target)
        legacy = run("fixed-rom-capability", "capability", *fixed)
        if (normal["board_status"] != "BLOCKED_BOARD" or normal["supports_live_board"]
                or legacy["board_status"] != "FIXED_ROM" or legacy["supports_rtl_uart_bundle"]):
            raise ValueError("incorrect physical capability reporting")
        bundle = folder / "bundle"
        original = args.scenario / "app/firmware.fvp"
        raw_log = args.scenario / "rtl/xsim.stdout"
        source_receipt = args.scenario / "receipt.json"
        source_hash = sha(source_receipt.read_bytes())
        built = run("prepare", "prepare", *target, "--firmware", original, "--bundle", bundle)
        manifest_hash = built["manifest_sha256"]
        if (bundle / "uart.bin").read_bytes() != (args.scenario / "uart.bin").read_bytes():
            raise ValueError("generated packet differs from the RTL input")
        imported = ingest("ingest")
        if imported["boots"] != 2 or imported["status"] != "RTL_RECEIPT_VERIFIED":
            raise ValueError("unexpected boot count or evidence classification")
        run("fixed-rom-prepare", "prepare", *fixed, "--firmware", original, "--bundle", folder / "fixed",
            rejection="FIXED_ROM")
        run("exclusive-output", "prepare", *target, "--firmware", original, "--bundle", bundle,
            rejection="bundle directory already exists")
        ingest("wrong-receipt-hash", report_hash="0" * 64, rejection="digest mismatch")
        manifest_path = bundle / "manifest.json"
        manifest = json.loads(manifest_path.read_bytes())
        for key in ("contract_sha256", "package_sha256", "execution_scope"):
            case = folder / ("changed-" + key)
            case.mkdir()
            for filename in ("firmware.fvp", "uart.bin"):
                (case / filename).write_bytes((bundle / filename).read_bytes())
            changed = manifest | {key: "BOARD_MEASURED" if key == "execution_scope" else "0" * 64}
            encoded = (json.dumps(changed) + "\n").encode("ascii")
            (case / manifest_path.name).write_bytes(encoded)
            ingest(case.name, bundle_path=case, bundle_hash=sha(encoded), rejection="replay identity")
        fake_board = folder / "relabelled-board.json"
        relabelled = json.loads(source_receipt.read_bytes()) | {"evidence_level": "BOARD_MEASURED"}
        fake_board.write_text(json.dumps(relabelled) + "\n", encoding="ascii")
        ingest("relabelled-board", report_path=fake_board, report_hash=sha(fake_board.read_bytes()),
               rejection="expected a successful pinned RTL receipt")
        shortened = folder / "incomplete-xsim.log"
        shortened.write_bytes(raw_log.read_bytes().replace(b"FV_SOC_DONE", b"FV_TERMINATED", 1))
        ingest("tampered-log", log_path=shortened, rejection="matching raw XSim log")
        # Rehash the independently truncated log to exercise raw outcome validation too.
        modified = json.loads(source_receipt.read_bytes())
        modified["files_sha256"]["rtl/xsim.stdout"] = sha(shortened.read_bytes())
        negative_receipt = folder / "negative-rtlsim.json"
        negative_receipt.write_text(json.dumps(modified) + "\n", encoding="ascii")
        ingest("missing-terminal", log_path=shortened, report_path=negative_receipt,
               report_hash=sha(negative_receipt.read_bytes()), rejection="terminal marker")
        receipt.update(exit=0, hardware_commit=imported["hardware_commit"], contract_sha256=imported["contract_sha256"],
                       original_receipt_sha256=source_hash, board_status="BLOCKED_BOARD", boot_count=imported["boots"])
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        receipt["error"] = str(error)
    receipt["files_sha256"] = {file.relative_to(folder).as_posix(): sha(file.read_bytes())
                               for file in sorted(folder.rglob("*")) if file.is_file()}
    (folder / "receipt.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="ascii", newline="\n")
    print(run_id)
    return receipt["exit"]


if __name__ == "__main__":
    raise SystemExit(main())
