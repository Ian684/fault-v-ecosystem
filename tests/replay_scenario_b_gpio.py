"""Revalidate an exited Verilator run whose first asynchronous records carry -1."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
from struct import pack
from uuid import uuid4

from run_rtl import ROOT, load_profile, sha
from run_soc_dma import normalize_verilator_boots, verify_output


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("receipt", type=Path)
    args = cli.parse_args()
    raw = args.receipt.read_bytes()
    previous = json.loads(raw)
    profile, lock = load_profile("fv1-asic-core")
    source_dir = args.receipt.parent

    def checked(name):
        content = (source_dir / name).read_bytes()
        if sha(content) != previous["files_sha256"][name]:
            raise ValueError(f"raw log identity mismatch: {name}")
        return content

    original = checked("rtl-verilator-run.stdout")
    build = json.loads(checked("rtl-verilator-run.json"))
    if (previous["hardware_commit"] != profile["hardware_commit"] or previous["contract_sha256"] != lock["contract_sha256"]
            or previous["error"] != "RTL timing markers missing or out of order" or build["exit"] != 0
            or "./obj_dir/Vconfigured_soc_bench" not in build["command"]):
        raise ValueError("receipt does not describe the completed RTL run with the known labeling issue")
    for name, digest in previous["rtl_sha256"].items():
        if name in lock["source_sha256"] and digest != lock["source_sha256"][name]:
            raise ValueError(f"copied RTL does not match the v1 lock: {name}")
    truth = previous["faultsim"]
    expected = previous["expected_logits"]
    uart = list(pack(f"<{len(expected)}iBB", *expected, previous["expected_class"], ord("N")))
    lines = original.decode().splitlines()
    reports = [line for line in lines if line.startswith("FV_GPIO_FEED ")]
    if (truth["uart"] != uart or reports != [f"FV_GPIO_FEED {boot} {truth['gpio_bits']}" for boot in range(2)]
            or previous["corrupted_parameter_control"]["uart"]):
        raise ValueError("raw pin input, UART values or corrupted-input control disagree")
    joined = normalize_verilator_boots("\n".join(line for line in lines if not line.startswith("FV_GPIO_FEED ")))
    wanted = {"halt": truth["halt"], "output": {"gpio_out": 7, "program_status": 1, "uart_data": ord("N")},
              "uart": uart, "dma": [], "stack_writes": None}
    run_id = datetime.now(timezone.utc).strftime("k8-scenario-b-gpio-replay-%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    out = ROOT / "evidence" / run_id
    out.mkdir()
    result = {**previous, "run_id": run_id, "exit": 1, "bound_work": previous["run_id"],
              "original_receipt_sha256": sha(raw), "rtl_gpio_bits_per_boot": truth["gpio_bits"],
              "replay_scope": "First boot identified by CRC boundary and explicit terminal delimiter; no new RTL execution."}
    result.pop("error")
    verify_output(joined, [wanted] * 2, result, timing_cases=1)
    result.update(exit=0, compared_rtl_boots=2)
    (out / "rtl-original.stdout").write_bytes(original)
    (out / "rtl-original.json").write_bytes(checked("rtl-verilator-run.json"))
    (out / "rtl-normalized.stdout").write_text(joined + "\n", encoding="utf-8", newline="\n")
    result["files_sha256"] = {p.name: sha(p.read_bytes()) for p in out.iterdir()}
    (out / "receipt.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(run_id)


if __name__ == "__main__":
    main()
