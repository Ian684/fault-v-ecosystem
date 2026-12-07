"""Verify fresh FaultCC build and explain commands in a separate local work directory."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import sys
from uuid import uuid4

from run_rtl import ROOT, execute, sha


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("model", type=Path)
    cli.add_argument("sample", type=Path)
    args = cli.parse_args()
    run = datetime.now(timezone.utc).strftime("k3-cc-deploy-cli-%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    work, evidence = ROOT / ".tooling" / run, ROOT / "evidence" / run
    work.mkdir()
    evidence.mkdir()
    command = [sys.executable, "-B", str(ROOT / "fv.py"), "cc"]
    app = work / "firmware"
    model, sample = args.model.resolve(), args.sample.resolve()
    build = [*command, "compile", str(model), "--target", "fv1-asic-core", "--mode", "full", "--input", str(sample)]
    explain = [*command, "explain", str(app / "firmware.fvp"), "--target", "fv1-asic-core"]
    manifest = json.loads(execute([*build, "--out", str(app)], evidence, "compile"))
    if (json.loads(execute(explain, evidence, "explain")) != manifest
            or manifest["ir"]["source_sha256"] != sha(model.read_bytes())
            or manifest["gpio"]["input_sha256"] != sha(sample.read_bytes())):
        raise ValueError("explanation or frozen inputs differ from compilation")
    (evidence / "firmware.fvp").write_bytes((app / "firmware.fvp").read_bytes())
    with (app / "uart.bin").open("ab") as stream:
        stream.write(b"changed")
    controls = [
        ("tampered-uart", explain, None, b"deployment artifact identity differs: uart.bin"),
        ("unsupported-mode", [*build, "--mode", "certified", "--out", str(work / "mode")], work / "mode",
         b"unsupported compiler deployment mode"),
        ("unsupported-target", [*build, "--target", "fv1-fpga-demo", "--out", str(work / "target")], work / "target",
         b"canonical ONNX deployment requires the v1 ASIC target"),
        ("oversize-input", [*build, "--input", str(model), "--out", str(work / "input")], work / "input",
         b"file exceeds"),
    ]
    for name, argv, output, expected in controls:
        proc = subprocess.run(argv, cwd=evidence, capture_output=True, timeout=30)
        (evidence / f"{name}.stderr").write_bytes(proc.stderr)
        (evidence / f"{name}.json").write_text(json.dumps({"command": argv, "exit": proc.returncode}),
                                               encoding="utf-8", newline="\n")
        if proc.returncode != 1 or expected not in proc.stderr or (output is not None and output.exists()):
            raise ValueError(f"incorrect deployment rejection: {name}")
    result = {"run_id": run, "exit": 0, "negative_controls": len(controls), "target": manifest["target"],
              "hardware_commit": manifest["hardware_commit"], "contract_sha256": manifest["contract_sha256"],
              "model_sha256": manifest["ir"]["source_sha256"], "input_sha256": manifest["gpio"]["input_sha256"],
              "files_sha256": {p.name: sha(p.read_bytes()) for p in sorted(evidence.iterdir())}}
    (evidence / "receipt.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(run)


if __name__ == "__main__":
    main()
