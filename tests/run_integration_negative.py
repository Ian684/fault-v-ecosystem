"""Run integration rejection controls against copies of previously verified artifacts."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import sys
from uuid import uuid4

from run_rtl import ROOT, sha

A = ROOT / "evidence/k8-scenario-a-v1-20261204T120828Z-9ccde073"
B = ROOT / "evidence/k8-scenario-b-onnx-20261204T124840Z-3f7b994a"
ASIC = ["--target", "fv1-asic-core"]


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--compiler-python", required=True, type=Path)
    args = cli.parse_args()
    run = datetime.now(timezone.utc).strftime("k8-negative-%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    out = ROOT / "evidence" / run
    out.mkdir()
    commands = {}

    def checked(folder, name):
        raw = (folder / name).read_bytes()
        receipt = json.loads((folder / "receipt.json").read_bytes())
        if sha(raw) != receipt["files_sha256"][name]:
            raise ValueError(f"source identity mismatch: {name}")
        return raw

    def record(name, command, expected=None, interpreter=sys.executable):
        argv = [str(interpreter), "-B", str(ROOT / "fv.py"), *map(str, command)]
        result = subprocess.run(argv, cwd=ROOT, capture_output=True, timeout=30)
        (out / f"{name}.stdout").write_bytes(result.stdout)
        (out / f"{name}.stderr").write_bytes(result.stderr)
        commands[name] = {"command": argv, "exit": result.returncode, "expected_diagnostic": expected}
        if expected is None:
            if result.returncode != 0:
                raise ValueError(f"{name}: baseline command failed")
        elif result.returncode == 0 or expected.encode("ascii") not in result.stderr + result.stdout:
            raise ValueError(f"{name}: expected rejection {expected!r}")

    package = A / "app/firmware.fvp"
    manifest = json.loads(checked(A, "app/firmware.fvp"))
    trace = A / "scenario-a.jsonl"
    rows = checked(A, "scenario-a.jsonl").splitlines()
    graph = "kws10_primary_flat/model.onnx"
    mutated = "kws10_primary_flat/wrong-rounding.onnx"
    checked(B, graph)
    checked(B, mutated)
    record("package-baseline", ["firmware", "inspect", package, *ASIC])
    record("trace-baseline", ["sim", "replay", package, *ASIC, "--trace", trace])
    record("model-baseline", ["cc", "inspect", B / graph, *ASIC, "--format", "native-onnx"], interpreter=args.compiler_python)
    record("fixed-rom-rejects-package", ["firmware", "inspect", package, "--target", "fv1-fpga-demo"], "UNSUPPORTED_TARGET")
    wrong = out / "stale-contract.fvp"
    wrong.write_text(json.dumps({**manifest, "contract_sha256": "0" * 64}), encoding="ascii")
    record("stale-package-contract", ["sim", "run", wrong, *ASIC], "firmware manifest ABI or identity mismatch")
    stale_trace = out / "trace-other-package.jsonl"
    header = {**json.loads(rows[0]), "package_sha256": "0" * 64}
    stale_trace.write_bytes(b"\n".join([json.dumps(header).encode("ascii"), *rows[1:]]) + b"\n")
    record("stale-trace-package", ["sim", "replay", package, *ASIC, "--trace", stale_trace], "first trace difference at record 0")
    record("step-budget", ["sim", "run", package, *ASIC, "--max-steps", 2000001], "max steps must be between")
    reject_output = out / "rejected.c"
    record("conflicting-model-arithmetic", ["cc", "lower", B / mutated, *ASIC, "--format", "native-onnx", "--output", reject_output],
           "canonical", args.compiler_python)
    if reject_output.exists():
        raise ValueError("model rejection left a generated output")
    receipt = {"run_id": run, "exit": 0, "scope": "host integration boundaries", "commands": commands,
               "files_sha256": {file.name: sha(file.read_bytes()) for file in out.iterdir()}}
    (out / "receipt.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(run)


if __name__ == "__main__":
    main()
