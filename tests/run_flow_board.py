"""Run the result of `fv v2 check` on the PYNQ-Z2: the same image, and the example windows as one stream, in two boots.

The answers are judged against the model reference (fault-nn/stream_v2.py), computed here from the network and not from the
image. The board stamps every output word in clock cycles. Its host delivers the samples as fast as it can, so an interval
between two answers contains the time that the chip waited for input. The bound of `fv v2 time` does not contain that time.

Needs an open board session (tests/board_relay.py, ADR 0044). FaultStudio calls it for the page flow.html.

  python tests/run_flow_board.py CHECK_DIR [--evidence]
"""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests"), *(str(ROOT / "packages" / name) for name in ("fault-cc", "fault-nn", "fault-sdk", "fault-sim"))]
import native  # noqa: E402
import prove_v2  # noqa: E402
import run_v2_board as board  # noqa: E402
import v2_bundle  # noqa: E402

KEPT = ("report.json", "network.json", "input.hex", "expected.hex", "image/load.hex", "image/image.json")


def reference(folder, report):
    """The output words of the model for the played samples."""
    network = json.loads((folder / "network.json").read_bytes())
    ir = native.parse(network, report["import"]["onnx_sha256"])
    return prove_v2.expected_words(ir, report["replay"]["samples"], report["hop"], None)


def times(entries, report, clock_mhz):
    """What the stamps of one boot say, in cycles and against the time that the sensor needs."""
    size = len(report["classes"]) + 2
    ends = [stamp for stamp, _ in entries][size - 1::size]
    apart = sorted(b - a for a, b in zip(ends, ends[1:]))
    longest = report["time"]["longest_cycles"]["hop"] if report["time"]["result"] == "BOUNDED" else None
    signal = 1000 * report["hop"] / report["sample_rate"]
    return {"hops": len(ends), "interval_cycles": {"shortest": apart[0], "median": apart[len(apart) // 2], "longest": apart[-1]},
            "longest_ms": round(apart[-1] / clock_mhz / 1000, 4), "hop_ms": round(signal, 4),
            "always_in_time": apart[-1] / clock_mhz / 1000 <= signal,
            "times_faster_than_the_sensor": round(signal * (len(ends) - 1) / ((ends[-1] - ends[0]) / clock_mhz / 1000), 1),
            "intervals_within_the_bound": longest and sum(gap <= longest for gap in apart)}


def run(folder, run_id, scratch):
    report = json.loads((folder / "report.json").read_bytes())
    if report["target"] != v2_bundle.TARGET or "replay" not in report:
        raise ValueError("this folder has no image for the board")
    expected = reference(folder, report)
    if expected != board.words_of(folder / "expected.hex"):
        raise ValueError("the model reference differs from the words of FaultSim")
    bundle = v2_bundle.prepare(folder / "image", board.words_of(folder / "input.hex"), "stream", len(expected), scratch / "bundle")
    code, out, err = board.remote(f"sha256sum {board.RUNNER}")
    if code or out.split()[0] != board.RUNNER_SHA256:
        raise ValueError(f"the runner on the board is not the reviewed one {err}".strip())
    there, name = board.new_folder(), board.receipt_file(run_id, 0, "flow")
    try:
        board.send(scratch / "bundle", there)
        code, out, err = board.remote(f"sudo -n /usr/bin/python3 {board.RUNNER} {board.safe(there, board.REMOTE_FOLDER)} {name} --program", 900)
        missing, raw, detail = board.remote(f"cat /var/lib/fv2-board/{name}")
    finally:
        board.remote(f"rm -r -- {board.safe(there, board.REMOTE_FOLDER)}")
    if missing or not raw.strip():
        raise ValueError(f"the board gave no record: {(err + detail)[-400:]}")
    (scratch / "board.jsonl").write_text(raw, encoding="utf-8", newline="\n")
    verdict = v2_bundle.ingest(scratch / "bundle", scratch / "board.jsonl", expected)
    boots = [event for event in map(json.loads, raw.splitlines()) if event["event"] == "boot"]
    clock = report["time"]["clock_mhz"]
    return {"run_id": run_id, "evidence_level": "BOARD_MEASURED", "target": report["target"], "runner_exit": code,
            "load_sha256": bundle["files_sha256"]["load.hex"], "same_image": bundle["files_sha256"]["load.hex"] == report["load_sha256"],
            "answers": len(expected) // (len(report["classes"]) + 2), "verdict": verdict["verdict"], "checks": verdict["checks"],
            "boots": [{**row, **times(boot["entries"], report, clock)} for row, boot in zip(verdict["boots"], boots)]}


def main():
    cli = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    cli.add_argument("folder", type=Path, help="output folder of `fv v2 check`")
    cli.add_argument("--evidence", action="store_true", help="keep the records in evidence/")
    args = cli.parse_args()
    run_id = datetime.now(timezone.utc).strftime("flow-board-%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    with TemporaryDirectory(prefix="flow-board-") as temp:
        result = run(args.folder, run_id, Path(temp))
        if args.evidence:
            kept = ROOT / "evidence" / run_id
            kept.mkdir()
            for source in [args.folder / name for name in KEPT] + [Path(temp) / "board.jsonl", Path(temp) / "bundle/manifest.json"]:
                shutil.copyfile(source, kept / source.name)
            files = {path.name: board.sha(path.read_bytes()) for path in sorted(kept.iterdir())}
            software = {name: board.sha((ROOT / name).read_bytes()) for name in (
                "tests/run_flow_board.py", "tests/run_v2_board.py", "packages/fault-sdk/v2_bundle.py", "packages/fault-sdk/v2_board_run.py",
                "packages/fault-nn/stream_v2.py", "packages/fault-cc/check_v2.py", "packages/fault-cc/time_v2.py")}
            (kept / "receipt.json").write_text(json.dumps({**result, "files_sha256": files, "software_sha256": software}, indent=1) + "\n",
                                               encoding="ascii")
    print(json.dumps(result))
    return int(result["verdict"] != "PASS")


if __name__ == "__main__":
    sys.exit(main())
