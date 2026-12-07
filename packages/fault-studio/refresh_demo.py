"""Pack verified local evidence into an offline Studio demonstration."""
from hashlib import sha256
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DIST = Path(__file__).resolve().parent / "dist"
WAVE = "k5-debug-vcd-20261204T102105Z-27ed8677"
RUNTIME = "k4-os-v1-20261204T100346Z-5c0809f7"
INTEGRATION_B = "k8-scenario-b-audit-20261207T033622Z-0be05637"
INTEGRATION_C = "k8-scenario-c-audit-20261204T125335Z-43cc6499"
COMPILE = "k3-cc-native-v1-20261204T094743Z-c9345544"


def read(run):
    folder = ROOT / "evidence" / run
    receipt = json.loads((folder / "receipt.json").read_bytes())
    if receipt["exit"]:
        raise ValueError(f"unsuccessful demo evidence: {run}")
    return folder, receipt


def main():
    folder, audit = read(WAVE)
    wrapped = (folder / "actual-rtl.stdout").read_bytes()
    if sha256(wrapped).hexdigest() != audit["files_sha256"]["actual-rtl.stdout"]:
        raise ValueError("parsed VCD output does not match the verification receipt")
    rtl_id = audit["actual_rtl"]["run_id"]
    rtl_path, rtl = read(rtl_id)
    if sha256((rtl_path / "waveform.vcd").read_bytes()).hexdigest() != audit["actual_rtl"]["waveform_sha256"]:
        raise ValueError("original VCD does not match the verified hash")
    signal = json.loads(wrapped)
    if signal["omitted_changes"] or signal["last_time_fs"] <= 0 or rtl["hardware_commit"] is None:
        raise ValueError("incomplete waveform")
    _, runtime = read(RUNTIME)
    _, compile_run = read(COMPILE)
    _, models = read(INTEGRATION_B)
    _, workload = read(INTEGRATION_C)
    data = {
        "wave": rtl_id, "target": rtl["target"], "hardware": rtl["hardware_commit"],
        "wave_hash": audit["actual_rtl"]["waveform_sha256"], "boots": len(rtl["rtl_observations"]),
        "snapshot": signal, "runtime_receipt": RUNTIME, "compile_receipt": COMPILE,
        "runtime_tasks": runtime["checked_non_ai_dispatches"], "runtime_dots": runtime["independently_checked_dot_jobs"],
        "model_integration_receipt": INTEGRATION_B, "workload_integration_receipt": INTEGRATION_C,
        "full_models": len(models["models"]),
        "model_boots": sum(len(model["rtl_boots"]) for model in models["models"].values()),
        "joint_inputs": sum(task["joint_inputs"] for task in workload["tasks"]["classifier_tasks"]),
        "non_ai_dispatches": workload["tasks"]["non_ai_dispatches_per_boot"],
        "runtime_cycles": runtime["kernel_cycles"][0], "compile_cycles": compile_run["kernel_cycles"][0],
    }
    payload = "window.FAULT_V_DEMO = " + json.dumps(data, ensure_ascii=True, indent=2) + ";\n"
    (DIST / "evidence.js").write_text(payload, encoding="ascii", newline="\n")
    print(sha256(payload.encode("ascii")).hexdigest())


if __name__ == "__main__":
    main()
