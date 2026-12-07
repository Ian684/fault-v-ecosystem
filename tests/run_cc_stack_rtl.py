"""Measure the RISC-V stack pointer across two fresh RTL boots of a frozen model."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
from uuid import uuid4

from run_rtl import ROOT, load_profile, sha
from run_scenario_b_gpio import FREEZES, prepare, verify_stack
from run_sdk_smoke import module_at
from run_soc_dma import run_rtl


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("integration", type=Path)
    cli.add_argument("model", choices=FREEZES)
    cli.add_argument("--hardware", type=Path, required=True)
    cli.add_argument("--verilator-wsl", required=True)
    args = cli.parse_args()
    run = datetime.now(timezone.utc).strftime("k3-cc-stack-rtl-%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    work, evidence = ROOT / ".tooling" / run, ROOT / "evidence" / run
    work.mkdir()
    evidence.mkdir()
    profile, lock = load_profile("fv1-asic-core")
    result = {"run_id": run, "model": args.model, "exit": 1, "evidence_level": "SIM",
              "hardware_commit": profile["hardware_commit"], "contract_sha256": lock["contract_sha256"]}
    try:
        audit_raw = args.integration.read_bytes()
        audit = json.loads(audit_raw)
        bound = audit["models"][args.model]
        reference_raw = (ROOT / "evidence" / bound["firmware_run"] / "receipt.json").read_bytes()
        reference = json.loads(reference_raw)
        if (audit["exit"] or reference["exit"] or sha(reference_raw) != bound["firmware_receipt_sha256"]
                or reference["hardware_commit"] != profile["hardware_commit"]
                or reference["contract_sha256"] != lock["contract_sha256"]):
            raise ValueError("integration receipt or target identity differs")
        _, expected, _, parameters, sample = prepare(args.hardware, args.model, work, profile)
        firmware = module_at("stack_firmware", ROOT / "packages/fault-sdk/firmware.py")
        uart = module_at("stack_uart", ROOT / "packages/fault-sdk/uart_boot.py")
        package = (args.integration.parent / f"{args.model}.fvp").read_bytes()
        manifest, rom = firmware.inspect(package, profile, lock)
        packet = uart.encode_packet(rom, profile)
        observed_hashes = {"package_sha256": sha(package), "firmware_sha256": sha(rom), "uart_sha256": sha(packet),
                           "parameter_sha256": sha(parameters), "input_sha256": sha(sample)}
        if (observed_hashes["package_sha256"] != bound["package_sha256"]
                or any(reference[key] != value for key, value in observed_hashes.items())
                or expected["logits"] != reference["expected_logits"] or expected["class"] != reference["expected_class"]):
            raise ValueError("frozen firmware, input or model output identity differs")
        result.update(observed_hashes, integration_sha256=sha(audit_raw), reference_sha256=sha(reference_raw))
        sim = reference["faultsim"]
        boot = {"halt": sim["halt"], "output": sim["output"], "uart": sim["uart"], "dma": [], "stack_writes": None}
        run_rtl(args, work, profile, lock, packet, [boot] * 2, result, uart_clks=16,
                run_clks=20 * sim["retired"], timing_cases=1, sim_timeout=1800,
                gpio_payload=parameters + sample, verilator_wsl=args.verilator_wsl, uart_bytes=len(sim["uart"]))
        result.update(verify_stack(profile, manifest, result["rtl_stack_ranges"]), exit=0)
    except (ImportError, KeyError, OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
        result["error"] = str(exc)
    rtl = work / "rtl"
    result["files_sha256"] = {}
    for path in sorted(rtl.glob("*")):
        if path.is_file() and path.suffix in (".sv", ".json", ".stdout", ".stderr") and (
                path.suffix != ".sv" or path.name in ("configured_soc_bench.sv", "tb_soc_dma.sv")):
            raw = path.read_bytes()
            (evidence / path.name).write_bytes(raw)
            result["files_sha256"][path.name] = sha(raw)
    (evidence / "receipt.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(run, result.get("error", f"stack peak {result.get('observed_stack_peak')} bytes"))
    return result["exit"]


if __name__ == "__main__":
    raise SystemExit(main())
