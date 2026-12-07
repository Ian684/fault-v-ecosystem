"""Check same-interval profiler results against raw RTL snapshot arithmetic."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import sys
from uuid import uuid4

from run_rtl import ROOT, execute, sha


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("source", type=Path)
    args = cli.parse_args()
    run_id = datetime.now(timezone.utc).strftime("k5-debug-cpi-%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    folder = ROOT / "evidence" / run_id
    folder.mkdir()
    report = {"run_id": run_id, "exit": 1, "source_receipt_sha256": sha(args.source.read_bytes())}
    try:
        base = json.loads(args.source.read_bytes())
        raw = (args.source.parent / "rtl/xsim.stdout").read_bytes()
        if base["exit"] or sha(raw) != base["files_sha256"]["rtl/xsim.stdout"]:
            raise ValueError("incorrect original XSim evidence identity")
        samples = [tuple(map(int, row.split())) for row in
                   re.findall(rb"^FV_PROFILE (\d+ [12] \d+ \d+ \d+(?: \d+)?)\r?$", raw, re.MULTILINE)]
        if [(boot, marker) for boot, marker, *_ in samples] != [(0, 1), (0, 2), (1, 1), (1, 2)]:
            raise ValueError("unexpected count or order of RTL snapshots")
        actual = json.loads(execute([sys.executable, "-B", str(ROOT / "fv.py"), "debug", "profile",
                                     str(args.source.absolute())], folder, "profile"))
        sizes = []
        # Read the transaction markers independently of the profiler's line parser.
        categories = {"DMA_READ": "dma_reads", "DMA_WRITE": "dma_writes",
                      "ACC_READ": "dot4_reads", "ACC_WRITE": "dot4_writes"}
        transfers = [{key: 0 for key in categories.values()} for _ in samples[::2]]
        for marker, boot in re.findall(rb"^FV_(DMA_READ|DMA_WRITE|ACC_READ|ACC_WRITE) (\d+) ", raw, re.MULTILINE):
            transfers[int(boot)][categories[marker.decode("ascii")]] += 1
        for start, stop, observed, traffic in zip(samples[::2], samples[1::2], actual["boots"], transfers, strict=True):
            cycles, retired, issued, *occupancy = (end - begin for begin, end in zip(start[2:], stop[2:], strict=True))
            if cycles != base["kernel_cycles"][0] or issued != 4 or not 0 < retired <= cycles:
                raise ValueError("unexpected workload counter values")
            sizes.append((cycles, retired, issued, *occupancy))
            if occupancy:
                occupied, = occupancy
                if (occupied != 3 * issued or observed["marker_interval_dot4_occupied_cycles"] != occupied
                        or observed["dot4_pipeline_occupied_cycle_fraction"] != occupied / cycles):
                    raise ValueError("DOT4 pipeline occupancy differs from independent three-stage count")
            if (observed["marker_interval_retired"] != retired or observed["marker_interval_dot4_issues"] != issued
                    or observed["marker_interval_cycles"] != cycles or observed["cpi"] != cycles / retired
                    or observed["dot4_issue_cycle_fraction"] != issued / cycles
                    or observed["word_transactions_full_firmware"] != traffic
                    or observed["transaction_bytes_full_firmware"] != {key: 4 * value for key, value in traffic.items()}
                    or any(observed[key] is not None for key in ("mac_active_utilization", "fetch_stall_cycles",
                           "load_stall_cycles", "custom_stall_cycles", "state_hits", "state_invalidations", "bounds_fallbacks"))):
                raise ValueError("reported metrics differ from independent snapshot arithmetic")
        if sizes[0] != sizes[1]:
            raise ValueError("repeated boots yielded different profile counters")
        report.update(exit=0, source_run=base["run_id"], hardware_commit=base["hardware_commit"],
                      contract_sha256=base["contract_sha256"], snapshots=samples, profiled_boots=2,
                      full_firmware_traffic=transfers, measurement_boundary=actual["denominators"]["measurement_boundary"])
    except (OSError, RuntimeError, ValueError, KeyError) as error:
        report["error"] = str(error)
    report["files_sha256"] = {item.name: sha(item.read_bytes()) for item in sorted(folder.iterdir())}
    (folder / "receipt.json").write_text(json.dumps(report, indent=2) + "\n", encoding="ascii", newline="\n")
    print(run_id, report.get("error", "verified two CPI and DOT4 issue profiles"))
    return report["exit"]


if __name__ == "__main__":
    raise SystemExit(main())
