"""Rerun the original Zmmul dense images in isolation with a longer watchdog."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import re
from statistics import median
import subprocess
import sys
from uuid import uuid4

from run_rtl import ROOT, execute, hardware_blob, sha

sys.path.insert(0, str(ROOT / "packages/fault-lab"))
from audit_b3 import COMMIT, audit
from audit_b4 import read_stable


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--hardware", type=Path, required=True)
    cli.add_argument("--vivado", type=Path, required=True)
    cli.add_argument("--model", choices=("flat", "gap"), required=True)
    args = cli.parse_args()
    tag = "fv2_fw_b1_plain_MODE_DENSE"
    watchdog = 130_000_000
    run_id = datetime.now(timezone.utc).strftime("k5-b3-dense-%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    evidence = ROOT / "evidence" / run_id
    evidence.mkdir()
    work = ROOT / ".tooling" / run_id
    work.mkdir(parents=True)
    result = {"run_id": run_id, "exit": 1, "scope": "isolated Zmmul RTL run with archived image bytes",
              "hardware_commit": COMMIT, "model": args.model, "watchdog_cycles": watchdog}
    try:
        source = args.hardware / "v2/fpga/fw_v1/build" / args.model / "zmmul"
        images = {}
        for segment in ("imem", "dmem"):
            image = f"{tag}.{segment}.hex"
            raw = read_stable(source / image)
            (work / image).write_bytes(raw)
            images[segment] = sha(raw)
        args_raw = read_stable(source / "xsim/fw_args.txt")
        imem, dmem, windows, out, instructions = args_raw.decode("ascii").split()
        if (Path(imem).name != f"{tag}.imem.hex" or Path(dmem).name != f"{tag}.dmem.hex"
                or int(windows) != 16 or int(instructions) != len((work / Path(imem).name).read_bytes().splitlines())
                or not 0 <= int(out) <= 4096 - int(windows)):
            raise ValueError("archived dense arguments do not match the supplied images")
        new_args = f"{Path(imem).name} {Path(dmem).name} {windows} {out} {instructions}\n"
        (evidence / "fw_args.txt").write_text(new_args, encoding="ascii", newline="\n")
        (work / "fw_args.txt").write_bytes((evidence / "fw_args.txt").read_bytes())
        original_name = f"v2/evidence/g3/b3/{args.model}_result_{tag}.json"
        prior_raw = hardware_blob(args.hardware, COMMIT, original_name)
        (evidence / "original-summary.json").write_bytes(prior_raw)
        prior = json.loads(prior_raw)
        original_log = read_stable(source / f"xsim_{tag}.log")
        original = audit(original_log, prior)
        if not original["timeout"]:
            raise ValueError("original dense capture did not time out")
        result.update(images_sha256=images, original_log_sha256=sha(original_log),
                      original_completed_windows=original["completed_windows"])

        prefix = "v2/rtl/v1_zmmul/"
        tree = subprocess.check_output(["git", "-C", str(args.hardware), "ls-tree", "-r", "--name-only", COMMIT,
                                        "--", prefix], timeout=30).decode().splitlines()
        libs = ["fault_v_pkg.sv", "a_stream_pkg.sv"]
        sources = sorted(Path(name).name for name in tree if name.endswith(".sv"))
        sources = libs + [name for name in sources if name not in libs]
        hashes = {}
        for path in [*(prefix + name for name in sources), "final/design/macros/model.v",
                     "v2/rtl/perf/fv2_perf.sv", "v2/verify/fw_v1/tb_fw.sv"]:
            raw = hardware_blob(args.hardware, COMMIT, path)
            hashes[path] = sha(raw)
            if path.endswith("tb_fw.sv"):
                if raw.count(b"repeat (60000000)") != 1:
                    raise ValueError("unexpected original testbench watchdog")
                raw = raw.replace(b"repeat (60000000)", f"repeat ({watchdog})".encode("ascii"))
                (evidence / "tb_fw.sv").write_bytes(raw)
            (work / Path(path).name).write_bytes(raw)
        result["pinned_source_sha256"] = hashes
        tools = lambda name: str(args.vivado.resolve() / (name + ".bat" if sys.platform == "win32" else name))
        execute([tools("xvlog"), "--sv", *sources, "model.v", "fv2_perf.sv", "tb_fw.sv"], work, "xvlog")
        execute([tools("xelab"), "tb_fw", "-s", "tb_fw", "--debug", "off"], work, "xelab")
        output = execute([tools("xsim"), "tb_fw", "-runall", "-log", "repeat.log"], work, "xsim", timeout=1800)
        durations = [int(value) for value in re.findall(r"^WIN \d+ cycles=(\d+) at=", output, re.MULTILINE)]
        labels = [int(value) for value in re.findall(r"^OUT \d+ (-?\d+)\s*$", output, re.MULTILINE)]
        stop = re.search(r"^HALT cause=(\d+) status=(\d+) cycles=(\d+) retired=(\d+)", output, re.MULTILINE)
        cause, status, cycles, retired = map(int, stop.groups()) if stop else (0, 0, 0, 0)
        summary = {**prior, "got": labels, "per_window_cycles": durations, "halt_cause": cause,
                   "status": status, "total_cycles": cycles, "retired": retired,
                   "steady_median_cycles": median(durations[1:]) if len(durations) > 1 else None,
                   "class_agreement": sum(a == b for a, b in zip(labels, prior["expected"], strict=True)),
                   "verdict": "PASS" if (cause, status) == (9, 1) and labels == prior["expected"]
                   and len(durations) == int(windows) else "FAIL"}
        (evidence / "repeat-summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
        measured = audit(output.encode("utf-8"), summary)
        if durations[:original["completed_windows"]] != prior["per_window_cycles"]:
            raise ValueError("rerun disagrees with the original completed prefix")
        result.update(measured)
        result["exit"] = int(measured["verdict"] != "PASS")
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as exc:
        result["error"] = str(exc)
    for stage in ("xvlog", "xelab", "xsim"):
        for suffix in ("stdout", "stderr", "json"):
            log = work / f"{stage}.{suffix}"
            if log.is_file():
                (evidence / log.name).write_bytes(log.read_bytes())
    result["files_sha256"] = {p.name: sha(p.read_bytes()) for p in evidence.iterdir() if p.is_file()}
    (evidence / "receipt.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps({key: value for key, value in result.items() if key not in ("files_sha256", "pinned_source_sha256")}))
    return result["exit"]


if __name__ == "__main__":
    raise SystemExit(main())
