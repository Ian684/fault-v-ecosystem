"""Record the four package comparisons, random FaultSim runs and a two-boot v1 RTL check."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
from uuid import uuid4

from run_scenario_b_gpio import run_rtl, verify_stack
from test_cc_depthwise import ROOT, ARCHIVE, check_frozen, load_profile, run_case, sha


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--samples", type=Path, required=True)
    parser.add_argument("--hardware", type=Path, required=True)
    parser.add_argument("--verilator-wsl", default="Ubuntu-D")
    args = parser.parse_args()
    run = datetime.now(timezone.utc).strftime("o05-depthwise-%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    work, evidence = ROOT / ".tooling" / run, ROOT / "evidence" / run
    work.mkdir(parents=True)
    evidence.mkdir()
    print(run, flush=True)
    profile, lock = load_profile("fv1-asic-core")
    result = dict(run_id=run, exit=1, command=[sys.executable, "-B", *sys.argv], evidence_level="SIM",
                  target=profile["id"], hardware_commit=profile["hardware_commit"],
                  contract_sha256=lock["contract_sha256"], baseline=ARCHIVE.name, cases=[],
                  sources_sha256={p: sha((ROOT / p).read_bytes()) for p in (
                      "tests/test_cc_depthwise.py", "tests/run_cc_depthwise.py", "packages/fault-cc/native_onnx.py",
                      "packages/fault-cc/native.py", "packages/fault-cc/deploy.py", "packages/fault-cc/native_kernel.c")})
    try:
        result["models"] = check_frozen(args.samples, work)
        for seed in range(3):
            case = work / str(seed)
            case.mkdir()
            row = run_case(seed, case)
            result["cases"].append(row)
            for name in ("model.onnx", "sample.int8", "app/firmware.fvp", "app/gpio-input.bin", "app/uart.bin"):
                (evidence / f"{seed}-{Path(name).name}").write_bytes((case / name).read_bytes())
        app = work / "1/app"
        row = result["cases"][1]
        result["rtl_seed"] = 1
        boot = dict(halt=row["sim"]["halt"], output=dict(gpio_out=7, program_status=1, uart_data=78),
                    uart=row["uart"], dma=[], stack_writes=None)
        run_rtl(args, work, profile, lock, (app / "uart.bin").read_bytes(), [boot]*2, result,
                uart_clks=16, run_clks=20 * row["sim"]["retired"], timing_cases=1, sim_timeout=1800,
                gpio_payload=(app / "gpio-input.bin").read_bytes(), verilator_wsl=args.verilator_wsl,
                uart_bytes=len(row["uart"]))
        deployment = json.loads((app / "deployment.json").read_bytes())
        result.update(verify_stack(profile, deployment, result["rtl_stack_ranges"]))
        result.update(exit=0, compared_rtl_boots=2)
    except Exception as error:
        result["error"] = str(error)
        raise
    finally:
        for path in (work / "rtl").glob("*"):
            if path.suffix in (".json", ".stdout", ".stderr"):
                (evidence / path.name).write_bytes(path.read_bytes())
        result["files_sha256"] = {p.name: sha(p.read_bytes()) for p in evidence.iterdir()}
        (evidence / "receipt.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
