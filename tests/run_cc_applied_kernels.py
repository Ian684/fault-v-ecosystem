"""Recompile the four audited public packages and record the kernel path each dot width takes."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
from uuid import uuid4

from run_rtl import ROOT, execute, sha


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("audit", type=Path, help="k8-scenario-b-audit receipt that binds the RTL-verified packages")
    args = cli.parse_args()
    audit_raw = args.audit.read_bytes()
    audit = json.loads(audit_raw)
    if audit["exit"] or audit["status"] != "COMPLETE_V1_SIMULATION":
        raise ValueError("audit did not complete")
    run_id = datetime.now(timezone.utc).strftime("k3-cc-applied-kernels-%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    evidence, local = ROOT / "evidence" / run_id, ROOT / ".tooling" / run_id
    evidence.mkdir()
    local.mkdir()
    receipt = {"run_id": run_id, "exit": 1, "evidence_level": "HOST",
               "scope": "Public v1 deployment manifest kernel trace; firmware bytes must equal the RTL-verified packages",
               "audit_run": audit["run_id"], "audit_receipt_sha256": sha(audit_raw), "models": {}}
    try:
        for name, row in audit["models"].items():
            old = row["public_compile_command"]
            if not old or old[3:5] != ["cc", "compile"]:
                raise ValueError(f"{name} was not built by the public compiler")
            out = local / name
            command = [sys.executable, "-B", str(ROOT / "fv.py"), "cc", "compile", old[5], "--target", "fv1-asic-core",
                       "--mode", "full", "--out", str(out), "--input", old[old.index("--input") + 1]]
            if "--backend" in old:
                command += ["--backend", old[old.index("--backend") + 1]]
            deployment = json.loads(execute(command, local, f"{name}-compile"))
            package = (out / "firmware.fvp").read_bytes()
            if sha(package) != row["package_sha256"]:
                raise ValueError(f"{name}: recompiled firmware differs from the RTL-verified package")
            kernel = deployment["kernel"]
            applied = kernel["applied"]
            packed = kernel["backend"] == "packed"
            for width, path in applied["dot"].items():
                w = int(width)
                expected = {"dot4_issues": w // 4, "scalar_lanes": w % 4} if packed else {"dot4_issues": 0, "scalar_lanes": w}
                if path != expected or width not in kernel["dot_width_decisions"]:
                    raise ValueError(f"{name}: applied path for width {w} is inconsistent")
            if applied["requantize"] != ("RQNT8" if packed else "scalar"):
                raise ValueError(f"{name}: requantize path is inconsistent")
            (evidence / f"{name}-deployment.json").write_text(json.dumps(deployment, indent=2) + "\n",
                                                               encoding="utf-8", newline="\n")
            receipt["models"][name] = {"package_sha256": sha(package), "rtl_firmware_run": row["firmware_run"],
                                       "backend": kernel["backend"], "selection": kernel["selection"],
                                       "applied": applied,
                                       "registry_recommendations": {w: d["backend"] for w, d in kernel["dot_width_decisions"].items()}}
        receipt["exit"] = 0
    except (KeyError, OSError, ValueError, RuntimeError) as exc:
        receipt["error"] = str(exc)
    for path in local.iterdir():
        if path.is_file() and path.suffix in (".json", ".stdout", ".stderr"):
            (evidence / path.name).write_bytes(path.read_bytes())
    receipt["files_sha256"] = {p.name: sha(p.read_bytes()) for p in sorted(evidence.iterdir())}
    (evidence / "receipt.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(run_id, "exit", receipt["exit"], receipt.get("error", ""))
    return receipt["exit"]


if __name__ == "__main__":
    raise SystemExit(main())
