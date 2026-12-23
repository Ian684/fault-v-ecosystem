"""Clean-checkout release profile for the v1 software stack.

From a separate, clean local checkout at the current commit this runs:
  1. the Scenario A reproduction (Windows and Linux host unit suites, then two RTL boots in each checkout);
  2. the public FaultCC compile of all four audited networks with the checkout's own fv.py, once with the audited
     CPU backend and once for the DOT4 engine. The package bytes must equal the packages that ran on the RTL, and
     the engine packages must give the logits and the cycles of the RTL on FaultSim's clock;
     then a 2.0 compile, whose load list must equal the one of the RTL run, and its proof for every input;
  3. the public FaultOS build of the Scenario C application with the checkout's fv.py. The package must equal the
     one that ran on the RTL, and it must finish on FaultSim's clock after the instructions and cycles of the RTL;
  4. the cross-module negative suite (INT07) from the checkout;
  5. `fv lab release-check` from the checkout, whose status must match its blockers and which must find every
     cited raw file (REL02 R2);
  6. the six K4 physical-record audits from the checkout, whose reports must equal the archived receipts
     apart from the run ID (REL02 R3);
  7. the two 2.0 board-record audits (G8 K4_75 and G10 K4_50, independent oracle from the held-out WAVs), whose
     verified sidecars must reproduce the archived results, with source hashes recorded as provenance.
  8. only with --board, a new full K4_75 board run and extended offline re-audit.
"""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
from uuid import uuid4

from run_rtl import ROOT, sha
from run_scenario_b_gpio import LAB_INPUTS, tune_window

AUDIT = "k8-scenario-b-audit-20261210T035958Z-8e1892f5"
ENGINE = LAB_INPUTS                                     # the RTL run of the engine packages
V2_TARGET = "fv2-pynq-k4_75"
V2_CASE = ("k7-v2-nn-20261223T094515Z-ba8ad617", "pu3_gap", 64)        # 2.0 RTL run, network, hop
OS_RTL = "v1-timed-rtl-20261223T003207Z-8d730264"        # the RTL run of the FaultOS application
MODEL_FIT = "k4-os-model-fit-20261204T100125Z-30784f6b"
PHYSICAL = {  # archived board receipt -> audit mode
    "k8-k4-physical-a-20261207T060841Z-cb5c3eb0": [],
    "k8-k4-physical-a-20261207T061638Z-3625f0ff": ["--telemetry"],
    "k8-k4-physical-b-20261207T063350Z-0b2fc460": ["--model", "pu3_gap"],
    "k8-k4-physical-b-20261207T063605Z-1ae4f8dd": ["--model", "kws10_primary_flat"],
    "k8-k4-physical-c-20261207T064515Z-7c1e97df": ["--cooperative"],
    "k8-k4-physical-c-20261207T064802Z-21ba805b": ["--recovery"],
}
V2_BOARD = {  # archived 2.0 board-record audit -> script
    "k8-g8-board-audit-20261207T035848Z-d94c4f0d": "tests/audit_g8_board.py",
    "k8-g10-board-audit-20261212T145559Z-e9875c7f": "tests/audit_g10_board.py",
}


def board_audit_result(folder):
    receipt = json.loads((folder / "receipt.json").read_bytes())
    raw = (folder / "audit.json").read_bytes()
    if sha(raw) != receipt["files_sha256"]["audit.json"]:
        raise ValueError(f"{folder.name}: audit.json digest mismatch")
    audit = json.loads(raw)
    if audit != {**receipt, "files_sha256": {}}:
        raise ValueError(f"{folder.name}: audit.json disagrees with receipt")
    provenance = audit.pop("software_sha256", None)
    for key in ("run_id", "files_sha256"):
        del audit[key]
    return audit, provenance


def run_board(checkout, python, call, result):
    evidence = checkout / "evidence"
    existing = {p.name for p in evidence.iterdir()}

    def step(name, prefix, script, *args):
        command = [str(python), "-B", str(checkout / "tests" / script), *args]
        output = call(name, command, checkout, 7200, check=False)
        # The board prints case progress before its final summary.
        match = re.search(rb"(?m)^(" + prefix + rb"-[0-9]{8}T[0-9]{6}Z-[0-9a-f]{8}) [01]\b", output)
        if not match or match[1].decode() in existing:
            raise ValueError(f"{name}: missing fresh run ID")
        run = match[1].decode()
        # Keep the raw records even if the temporary checkout is later removed.
        saved = ROOT / "evidence" / run
        shutil.copytree(evidence / run, saved)
        raw = (saved / "receipt.json").read_bytes()
        result[name] = {"run_id": run, "receipt_sha256": sha(raw)}
        record = json.loads(raw)
        if result["steps"][name]["exit"] or record["run_id"] != run or record["exit"] != 0:
            raise ValueError(f"{name}: failed run {run}")
        return record

    measured = step("board", b"k7-v2-board", "run_v2_board.py")
    audit = step("board_reaudit", b"k7-v2-board-reaudit", "run_v2_board_reaudit.py",
                 "--extra-run", measured["run_id"])
    reviewed = audit["receipts"][measured["run_id"]]
    if (reviewed["receipt_sha256"] != result["board"]["receipt_sha256"]
            or set(reviewed["cases"]) != set(measured["cases"]) or "os_seq" not in reviewed["cases"]
            or any(case["verdict"] != "PASS" for case in reviewed["cases"].values())):
        raise ValueError("re-audit did not verify the new board receipt")


def main():
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--board", action="store_true", help="run all 2.0 cases on the installed board and re-audit")
    cli.add_argument("--checkout", type=Path, required=True)
    cli.add_argument("--hardware", type=Path, required=True)
    cli.add_argument("--vivado", type=Path, required=True)
    cli.add_argument("--compiler-python", type=Path, default=ROOT / ".tooling/fault-cc-env/Scripts/python.exe")
    cli.add_argument("--wsl", default="Ubuntu-D")
    cli.add_argument("--spec", type=Path, required=True, help="the locked ecosystem specification")
    cli.add_argument("--audit-python", type=Path, default=ROOT.parent / "Fault_V2_Diamond/venv/Scripts/python.exe",
                     help="Python with NumPy and SciPy for the 2.0 board-record audits")
    cli.add_argument("--data", type=Path, default=ROOT.parent / "Fault_V2_Diamond/data",
                     help="hardware data folder with the board bundles and held-out WAVs")
    args = cli.parse_args()
    checkout, python = args.checkout.resolve(strict=True), str(args.compiler_python.resolve())
    if checkout == ROOT:
        cli.error("--checkout must be a separate local Git checkout")
    run_id = datetime.now(timezone.utc).strftime("k9-release-profile-%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    folder = ROOT / "evidence" / run_id
    folder.mkdir()
    work = ROOT / ".tooling" / run_id
    work.mkdir()
    result = {"run_id": run_id, "exit": 1, "evidence_level": "RTL",
              "scope": "v1 clean-checkout profile: host suites on Windows and Linux, Scenario A RTL, "
                       "Scenario B public compile of four networks for the CPU and for the DOT4 engine, a 2.0 compile with its "
                       "proof, Scenario C public FaultOS build and FaultSim run, "
                       "INT07 negative suite, release-check, K4 physical-record and 2.0 board-record re-audits from the checkout",
              "steps": {}}

    def call(name, command, cwd, timeout=900, *, check=True):
        proc = subprocess.run(command, cwd=cwd, capture_output=True, timeout=timeout)
        (folder / f"{name}.stdout").write_bytes(proc.stdout)
        (folder / f"{name}.stderr").write_bytes(proc.stderr)
        result["steps"][name] = {"argv": [str(part) for part in command], "cwd": str(cwd), "exit": proc.returncode}
        if check and proc.returncode:
            raise ValueError(f"{name} exited {proc.returncode}")
        return proc.stdout

    before = {path.name for path in (checkout / "evidence").iterdir()}
    try:
        commit = call("main-head", ["git", "rev-parse", "HEAD"], ROOT).decode().strip()
        if (call("checkout-head", ["git", "rev-parse", "HEAD"], checkout).decode().strip() != commit
                or call("checkout-clean", ["git", "status", "--porcelain=v1"], checkout)):
            raise ValueError("the checkout must be clean at the current commit")
        result["commit"] = commit

        repro = json.loads(call("scenario-a", [sys.executable, "-B", "tests/run_scenario_a_repro.py", "--checkout",
                                               str(checkout), "--hardware", str(args.hardware.resolve()),
                                               "--vivado", str(args.vivado.resolve()), "--wsl", args.wsl,
                                               "--compiler-python", python], ROOT, 1800))
        record = json.loads((ROOT / "evidence" / repro["run_id"] / "receipt.json").read_bytes())
        if record["exit"]:
            raise ValueError("Scenario A reproduction failed")
        result["scenario_a"] = {"run_id": repro["run_id"], "host_test_counts": record["host_test_counts"],
                                "rtl_runs": record["runs"], "package_sha256": record["matching"]["package_sha256"]}

        def fv(name, *command):
            return json.loads(call(name, [python, "-B", str(checkout / "fv.py"), *map(str, command)], checkout))

        def archived(run):
            return json.loads((checkout / "evidence" / run / "receipt.json").read_bytes())

        audit, engine = archived(AUDIT), archived(ENGINE)["networks"]
        graphs = checkout / "evidence" / audit["onnx_run"]
        result["scenario_b"] = {}
        for name, row in audit["models"].items():
            old, rtl, sample = row["public_compile_command"], engine[name], work / f"{name}.int8"
            sample.write_bytes(tune_window(name, checkout))
            audited = old[old.index("--backend") + 1] if "--backend" in old else "scalar"
            for backend, expected in ((audited, row["package_sha256"]), ("engine", rtl["package_sha256"])):
                out = work / f"{name}-{backend}"
                fv(f"compile-{name}-{backend}", "cc", "compile", graphs / name / "model.onnx", "--target", "fv1-asic-core",
                   "--mode", "full", "--backend", backend, "--input", sample, "--out", out)
                if sha((out / "firmware.fvp").read_bytes()) != expected:
                    raise ValueError(f"{name}: clean-checkout {backend} package differs from the RTL-verified package")
            seen = fv(f"clock-{name}", "cc", "run", out / "firmware.fvp", "--target", "fv1-asic-core")
            if (seen["logits"], seen["timing"]["gpio_1_to_2_cycles"]) != (rtl["logits"], rtl["windows"]):
                raise ValueError(f"{name}: the engine package does not run as it did on the RTL")
            result["scenario_b"][name] = {
                "package_sha256": row["package_sha256"], "rtl_firmware_run": row["firmware_run"],
                "engine": {"package_sha256": rtl["package_sha256"], "cycles": rtl["windows"], "rtl_run": ENGINE}}

        run, name, hop = V2_CASE
        case, model, image = archived(run)["models"][name], graphs / name / "model.onnx", work / "v2-image"
        built = fv("compile-v2", "v2", "compile", model, "--hop", hop, "--hops", case["hops"], "--target", V2_TARGET,
                   "--output-dir", image)
        proof = fv("prove-v2", "v2", "prove", image, model, "--target", V2_TARGET)
        if (sha((image / "load.hex").read_bytes()), proof["load_sha256"], proof["result"]) != (*[case["load_sha256"]] * 2, "PROVEN"):
            raise ValueError("the 2.0 image differs from the RTL-verified one or is not proven")
        result["v2_proof"] = {"network": name, "rtl_run": run, "load_sha256": case["load_sha256"],
                              "imem_words": built["imem_words"], "claim": proof["claim"]}

        out, rtl = work / "faultos", archived(OS_RTL)["faultos"]
        build = fv("os-build", "os", "build", "--target", "fv1-asic-core", "--models",
                   checkout / "evidence" / MODEL_FIT / "receipt.json", "--output-dir", out)
        if build["package_sha256"] != rtl["package_sha256"]:
            raise ValueError("clean-checkout FaultOS package differs from the RTL-verified package")
        sim = fv("os-sim", "sim", "run", out / "firmware.fvp", "--target", "fv1-asic-core", "--max-steps", 2_000_000,
                 "--cycles", "accurate")
        if sim["halt"][0] != 9 or sim["output"]["uart_data"] != 73 or sim["output"]["program_status"] != 1:
            raise ValueError("FaultOS application did not complete in FaultSim")
        if (sim["retirements"], sim["timing"]["cycles"]) != (rtl["retired"], rtl["cycles"]):
            raise ValueError("the FaultOS application does not run as it did on the RTL")
        result["scenario_c"] = {"package_sha256": build["package_sha256"], "rtl_run": OS_RTL,
                                "retirements": sim["retirements"], "cycles": sim["timing"]["cycles"], "output": sim["output"]}

        negative = call("integration-negative", [sys.executable, "-B", str(checkout / "tests/run_integration_negative.py"),
                                                 "--compiler-python", python], checkout)
        negative_id = negative.decode().split()[-1]
        if json.loads((checkout / "evidence" / negative_id / "receipt.json").read_bytes())["exit"]:
            raise ValueError("integration negative suite failed")
        result["integration_negative"] = negative_id

        release = subprocess.run([sys.executable, "-B", str(checkout / "fv.py"), "lab", "release-check", "--target",
                                  "fv1-asic-core", "--spec", str(args.spec.resolve(strict=True))],
                                 cwd=checkout, capture_output=True, timeout=120)
        (folder / "release-check.stdout").write_bytes(release.stdout)
        (folder / "release-check.stderr").write_bytes(release.stderr)
        report = json.loads(release.stdout)
        result["steps"]["release-check"] = {"cwd": str(checkout), "exit": release.returncode}
        blocked = bool(report["blockers"])
        if (release.returncode != int(blocked) or "missing_raw_evidence" in report
                or report["status"] != ("RELEASE_BLOCKED" if blocked else "RELEASE_CANDIDATE")
                # Open rows and unanswered owner inputs are allowed (h2 cleared in ADR 0032, board in ADR 0047).
                # Since ADR 0025 the 2.0 target is ACTIVE, so "target" is no longer an external blocker; a PASS
                # row must never be blocked by bad provenance, a stale or unknown target, or a failed receipt.
                or any("INVALID" in str(v) or str(v).startswith(("STALE", "UNKNOWN", "FAILED", "UNSUCCESSFUL"))
                       for v in report["blockers"].values())):
            raise ValueError("the clean-checkout release check found bad evidence or contradicts itself")
        result["release_check"] = {"status": report["status"], "blockers": report["blockers"],
                                   "evidence_receipts_verified": report["evidence_receipts_verified"]}

        result["physical_reaudit"] = {}
        for original, mode in PHYSICAL.items():
            raw = checkout / "evidence" / original / "physical.jsonl"
            fresh = call(f"physical-{original}", [sys.executable, "-B", str(checkout / "tests/audit_k4_physical.py"),
                                                  str(raw), *mode], checkout).decode().split()[-1]
            old, new = (json.loads((checkout / "evidence" / ident / "receipt.json").read_bytes())
                        for ident in (original, fresh))
            if {**old, "run_id": None} != {**new, "run_id": None}:
                raise ValueError(f"{original}: re-audit differs from the archived receipt")
            result["physical_reaudit"][original] = fresh

        result["v2_board_reaudit"] = {}
        for original, script in V2_BOARD.items():
            fresh = call(f"v2-board-{original}", [str(args.audit_python), "-B", str(checkout / script), "--hardware",
                                                  str(args.hardware.resolve()), "--data", str(args.data.resolve())],
                         checkout, 1800).decode().split()[0]
            (old, old_source), (new, new_source) = (board_audit_result(checkout / "evidence" / ident)
                                                   for ident in (original, fresh))
            result["v2_board_reaudit"][original] = {"run_id": fresh, "archived_software_sha256": old_source,
                                                    "fresh_software_sha256": new_source}
            if old != new:
                raise ValueError(f"{original}: re-audit differs from the archived receipt")
        if args.board:
            result["scope"] += ", new 2.0 board run and offline re-audit"
            run_board(checkout, python, call, result)
        result["exit"] = 0
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as exc:
        result["error"] = str(exc)
    # The checkout is removed later, so the runs made in it are kept here, failed ones too.
    for run in (checkout / "evidence").iterdir():
        if run.name not in before and not (ROOT / "evidence" / run.name).exists():
            shutil.copytree(run, ROOT / "evidence" / run.name)
    result["files_sha256"] = {path.name: sha(path.read_bytes()) for path in sorted(folder.iterdir())}
    (folder / "receipt.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps({key: result[key] for key in ("run_id", "exit", "error") if key in result}))
    return result["exit"]


if __name__ == "__main__":
    raise SystemExit(main())
