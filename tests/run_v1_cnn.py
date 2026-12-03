"""Fresh B0/B1/B2 reproduction on pinned FPGA demo RTL."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import sys
from uuid import uuid4

from run_rtl import ROOT, execute, hardware_blob, load_profile, sha

PREFIX = "demo/fault-v-cnn-demo-v1.0/cnn_build/"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--hardware", type=Path, required=True)
    parser.add_argument("--vivado", type=Path, required=True)
    args = parser.parse_args()
    profile, lock = load_profile("fv1-fpga-demo")
    run_id = datetime.now(timezone.utc).strftime("v1-cnn-%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    folder = ROOT / "evidence" / run_id
    folder.mkdir()
    sim = folder / "rtl"
    sim.mkdir()
    result = {"run_id": run_id, "target": profile["id"], "contract_sha256": lock["contract_sha256"],
              "hardware_commit": profile["hardware_commit"], "exit": 1, "evidence_level": "SIM",
              "boundary": "Accepted first kernel fetch to accepted end-boundary fetch; UART separately checked",
              "clock_hz": 50_000_000, "workload": "Original fixed-ROM synthetic CNN fixture, four inputs"}
    try:
        rtl = [key for key in lock["source_sha256"] if key.startswith(PREFIX + "rtl/")]
        paths = rtl + [PREFIX + name for name in ("board/fault_v_reset.sv", "board/fault_v_payload.sv",
                                                  "programs/stream_demo.mem", "verify/expected_uart.mem",
                                                  "verify/expected_cycles.mem", "verify/tb_cnn.sv")]
        hashes = {}
        for path in paths:
            raw = hardware_blob(args.hardware, profile["hardware_commit"], path)
            hashes[path] = sha(raw)
            if path in lock["source_sha256"] and hashes[path] != lock["source_sha256"][path]:
                raise ValueError(f"source hash mismatch: {path}")
            (sim / Path(path).name).write_bytes(raw)
        result["rtl_and_fixture_sha256"] = hashes
        libs = ["fault_v_pkg.sv", "a_stream_pkg.sv"]
        units = [Path(key).name for key in rtl if Path(key).name not in libs]
        suffix = ".bat" if sys.platform == "win32" else ""
        def tool(name):
            return str(args.vivado.resolve() / (name + suffix))

        execute([tool("xvlog"), "--sv", *libs, *units, "fault_v_reset.sv", "fault_v_payload.sv", "tb_cnn.sv"], sim, "xvlog")
        execute([tool("xelab"), "tb_cnn", "-s", "tb_cnn", "--mt", "off"], sim, "xelab")
        out = execute([tool("xsim"), "tb_cnn", "-runall"], sim, "xsim")
        records = [tuple(map(int, m)) for m in re.findall(r"CNN SELECTOR (\d+) PASS cycles=(\d+) dma=(\d+) acc=(\d+)", out)]
        if ([item[0] for item in records] != list(range(12)) or
                "CNN BENCHMARK PASSED: 1836 UART BYTES / 12 SELECTIONS" not in out or "Fatal:" in out):
            raise ValueError("incomplete CNN RTL acceptance output")
        result.update(exit=0, verified_uart_bytes=1836, results=[
            {"baseline": f"B{selector // 4}", "input_case": selector % 4, "cycles": cycles,
             "dma_jobs": dma, "accelerator_jobs": accel} for selector, cycles, dma, accel in records])
    except (ValueError, OSError, RuntimeError) as exc:
        result["error"] = str(exc)
    result["script_sha256"] = sha(Path(__file__).read_bytes())
    result["files_sha256"] = {p.relative_to(folder).as_posix(): sha(p.read_bytes())
                             for p in sorted(sim.glob("*")) if p.suffix in (".json", ".stdout", ".stderr", ".mem")}
    (folder / "receipt.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: v for k, v in result.items() if k not in {"files_sha256","rtl_and_fixture_sha256"}}, indent=2))
    return result["exit"]


if __name__ == "__main__":
    sys.exit(main())
