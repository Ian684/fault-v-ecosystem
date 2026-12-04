"""Execute the same FaultCC classifier-head firmware on two pinned external cores."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import subprocess
import sys
from uuid import uuid4

from run_external_cores import CV, PICO, materialize
from run_rtl import ROOT, execute, sha

CORES = (("picorv32", "B4", PICO, "https://github.com/YosysHQ/picorv32"),
         ("cv32e40p", "B5", CV, "https://github.com/openhwfoundation/cv32e40p"))
MODELS = {"speech": "k3-cc-v1-20261204T113154Z-6d2863b1",
          "paderborn": "k3-cc-v1-20261204T113158Z-d2bbad5c"}


def firmware(model):
    folder = ROOT / "evidence" / MODELS[model]
    receipt_raw = (folder / "receipt.json").read_bytes()
    receipt = json.loads(receipt_raw)
    raw = (folder / "app/firmware.bin").read_bytes()
    if (receipt["exit"] or receipt["run_id"] != MODELS[model] or receipt["firmware_sha256"] != sha(raw)
            or len(raw) % 4 or not 0 < len(raw) <= 16384):
        raise ValueError(f"firmware identity or size mismatch: {model}")
    image = [int.from_bytes(raw[offset:offset + 4], "little") for offset in range(0, len(raw), 4)]
    return "".join(f"{word:08x}\n" for word in image + [0] * (4096 - len(image))), receipt, sha(receipt_raw)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--vivado", type=Path, required=True)
    cli.add_argument("--cache", type=Path, default=ROOT / ".tooling/cores")
    args = cli.parse_args()
    run_id = datetime.now(timezone.utc).strftime("k5-external-heads-%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    evidence = ROOT / "evidence" / run_id
    evidence.mkdir()
    work = ROOT / ".tooling" / run_id
    work.mkdir(parents=True)
    bench = ROOT / "tests/rtl/tb_external_heads.sv"
    (evidence / bench.name).write_bytes(bench.read_bytes())
    results = {}

    def tool(name):
        return str(args.vivado.resolve() / (name + ".bat" if sys.platform == "win32" else name))

    for item in CORES:
        name, baseline, _, _ = item
        area = work / name
        archive = evidence / name
        archive.mkdir()
        row = {"baseline": baseline, "exit": 1}
        results[name] = row
        try:
            core, sources, includes = materialize(*item, area, args.cache)
            row.update(core)
            if baseline == "B5":
                row["config"]["COREV_PULP"] = 0
            (area / bench.name).write_bytes(bench.read_bytes())
            execute([tool("xvlog"), "--sv", *includes, *sources, bench.name], area, "xvlog")
            execute([tool("xelab"), f"tb_{name}_head", "-s", "head", "--mt", "off", "--timescale", "1ns/1ps"],
                    area, "xelab")
            runs = {}
            for model in MODELS:
                image, receipt, receipt_sha = firmware(model)
                (area / "firmware.mem").write_text(image, encoding="ascii", newline="\n")
                (archive / f"{model}.mem").write_bytes(image.encode("ascii"))
                output = execute([tool("xsim"), "head", "-runall"], area, model)
                timings = re.findall(r"^FV_KERNEL (\d+) (\d+)", output, re.MULTILINE)
                passed = re.findall(r"^FV_HEAD_PASS 2 (\d+)", output, re.MULTILINE)
                if [i for i, _ in timings] != ["0", "1"] or len(passed) != 1 or "Fatal:" in output:
                    raise ValueError(f"{baseline} {model} did not complete ONNX result checks")
                runs[model] = {"firmware_sha256": receipt["firmware_sha256"], "model_sha256": receipt["model_sha256"],
                               "oracle_receipt": receipt["run_id"], "oracle_receipt_sha256": receipt_sha,
                               "scalar_checks": receipt["compare_scalar_outputs_per_boot"],
                               "gpio_interval_cycles": [int(cycles) for _, cycles in timings],
                               "cycles_to_status_write": int(passed[0])}
            row.update(exit=0, runs=runs)
        except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as exc:
            row["error"] = str(exc)
        for p in area.iterdir() if area.is_dir() else ():
            if p.is_file() and (p.suffix in {".json", ".stderr", ".stdout", ".flist"}
                                or p.name in {"LICENSE", "COPYING"}):
                (archive / p.name).write_bytes(p.read_bytes())
    result = {"run_id": run_id, "exit": int(any(row["exit"] for row in results.values())), "evidence_level": "SIM",
              "scope": "Classification heads, fixed directed features, GPIO kernel timing, registered SRAM response",
              "script_sha256": sha(Path(__file__).read_bytes()),
              "results": results, "files_sha256": {p.relative_to(evidence).as_posix(): sha(p.read_bytes())
                                                      for p in evidence.rglob("*") if p.is_file()}}
    (evidence / "receipt.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps({"run_id": run_id, "exit": result["exit"], "results": {
        name: row.get("runs", row.get("error")) for name, row in results.items()}}))
    return result["exit"]


if __name__ == "__main__":
    raise SystemExit(main())
