"""Adopted 2.0 target: RTL mutations that the 2.0 NN differential check must catch (LAB06).

Each mutant is a one-site text change to a staged copy of a manifest-bound RTL file (the hardware repository is
never modified). `tests/run_v2_nn.py --rtl-patch` builds the bitstream sources with the change, runs real
FaultCC models through the bound compiler/firmware on the mutated 2.0 RTL and compares every hop with the
contract reference. A mutant is killed when that run reports a mismatch (or no complete output); each mutant's
failing receipt is kept. The unmutated control must pass in the same harness first.
"""
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import sys
from uuid import uuid4

from run_rtl import ROOT, sha

ENGINE, CHECK, CPU = "fv2_dot_engine2.sv", "fv2_ring_chk.sv", "fault_v_cpu.sv"
MUTANTS = [
    ("round_truncates", "math", ENGINE, "(48'd1 << (rqsh_r - 5'd1))", "48'd0"),
    ("clamp_126", "math", ENGINE, "if (v > 49'sd127) y = 8'd127;", "if (v > 49'sd126) y = 8'd126;"),
    ("relu_keeps_minus_one", "math", ENGINE, "else if (rl && v < 0) y = 8'd0;", "else if (rl && v < -1) y = 8'd0;"),
    ("dot4_lane3_duplicates_lane2", "math", ENGINE, "18'(p2[k][2]) + 18'(p2[k][3])", "18'(p2[k][2]) + 18'(p2[k][2])"),
    ("dot4_operand_b_unsigned", "math", ENGINE, "$signed(rb_data[j*8 +: 8])", "$signed({1'b0, rb_data[j*8 +: 8]})"),
    ("bias_table_dropped", "math", ENGINE, "s3[k] <= b2 ? bq2[k] :", "s3[k] <= b2 ? 32'sd0 :"),
    ("mulh_high_word_shifted", "math", CPU, "mul_p2[31:0]:mul_p2[63:32]", "mul_p2[31:0]:mul_p2[62:31]"),
    ("ring_write_wraps_early", "functional", CHECK, "+ 1'b1 == {1'b0, cap_o})", "+ 2'd2 == {1'b0, cap_o})"),
    ("ring_read_wrap_off_by_one", "functional", CHECK, "(W-1)'(sb + {2'b00, cap_i})",
     "(W-1)'(sb + {2'b00, cap_i} - 1'b1)"),
]
CASES = ["pu3_gap", "pu3_flat", "pu3_gap-full_scale", "pu3_flat-full_scale"]


def nn(hardware, patch=None, target="fv2-pynq-k4_75"):
    argv = [sys.executable, "-B", str(ROOT / "tests/run_v2_nn.py"), "--hardware", str(hardware), "--cases", *CASES,
            "--target", target]
    if patch:
        argv += ["--rtl-patch", str(patch)]
    proc = subprocess.run(argv, cwd=ROOT, capture_output=True, timeout=3600)
    line = json.loads(proc.stdout.decode().strip().splitlines()[-1])
    receipt = ROOT / "evidence" / line["run_id"] / "receipt.json"
    return proc.returncode, line, receipt


def main():
    hardware = Path(sys.argv[sys.argv.index("--hardware") + 1])
    target = sys.argv[sys.argv.index("--target") + 1] if "--target" in sys.argv else "fv2-pynq-k4_75"
    run_id = datetime.now(timezone.utc).strftime("k7-v2-mutations-%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    evidence, scratch = ROOT / "evidence" / run_id, ROOT / ".tooling" / run_id
    evidence.mkdir()
    scratch.mkdir()
    report = {"run_id": run_id, "exit": 1, "evidence_level": "SIM", "target": target,
              "harness": "tests/run_v2_nn.py --cases " + " ".join(CASES), "mutants": {}}
    try:
        code, line, receipt = nn(hardware, target=target)
        report["control"] = {"run_id": line["run_id"], "exit": code, "receipt_sha256": sha(receipt.read_bytes())}
        if code:
            raise ValueError(f"unmutated control failed: {line}")
        control = json.loads(receipt.read_text(encoding="utf-8"))
        report.update({key: control[key] for key in ("hardware_commit", "contract_sha256", "target_status")})
        for name, kind, file, old, new in MUTANTS:
            patch = scratch / f"{name}.json"
            patch.write_text(json.dumps({"file": file, "old": old, "new": new, "mutant": name}), encoding="ascii")
            code, line, receipt = nn(hardware, patch, target)
            data = json.loads(receipt.read_text(encoding="utf-8"))
            applied = data.get("rtl_patch", {}).get("old") == old
            outcomes = {case: {"verdict": item.get("verdict"),
                               "hops_matching": [b["hops_matching_reference"] for b in item["boots"]],
                               "hops": item["hops"]} for case, item in data.get("models", {}).items()}
            error = data.get("error") or ""
            # Killed: a hop differs from the contract reference, or the RTL/firmware itself reported a sequencer
            # error record (0xEE...) instead of results. A build or staging failure is not a kill.
            detection = ("reference_mismatch" if "models differ" in error else
                         "error_record" if "unexpected record word ee" in error else None)
            killed = applied and code != 0 and detection is not None
            report["mutants"][name] = {"kind": kind, "file": file, "old": old, "new": new, "run_id": line["run_id"],
                                       "exit": code, "applied": applied, "outcomes": outcomes,
                                       "error": data.get("error"), "detection": detection,
                                       "receipt_sha256": sha(receipt.read_bytes()),
                                       "verdict": "KILLED" if killed else ("NOT_APPLIED" if not applied else "SURVIVED")}
        killed = [n for n, m in report["mutants"].items() if m["verdict"] == "KILLED"]
        report["killed"] = len(killed)
        report["killed_math"] = sum(report["mutants"][n]["kind"] == "math" for n in killed)
        report["killed_by_reference_mismatch"] = sum(report["mutants"][n]["detection"] == "reference_mismatch"
                                                     for n in killed)
        report["survived"] = [n for n, m in report["mutants"].items() if m["verdict"] != "KILLED"]
        report["exit"] = 0 if len(killed) >= 8 else 1
        if report["exit"]:
            report["error"] = f"only {len(killed)} mutants killed"
    except (OSError, ValueError, KeyError, IndexError, subprocess.TimeoutExpired) as error:
        report["error"] = str(error)
    for path in scratch.iterdir():
        (evidence / path.name).write_bytes(path.read_bytes())
    report["files_sha256"] = {path.name: sha(path.read_bytes()) for path in sorted(evidence.iterdir())}
    (evidence / "receipt.json").write_text(json.dumps(report, indent=2) + "\n", encoding="ascii", newline="\n")
    print(json.dumps({key: report[key] for key in ("run_id", "exit", "error", "killed") if key in report}))
    return report["exit"]


if __name__ == "__main__":
    raise SystemExit(main())
