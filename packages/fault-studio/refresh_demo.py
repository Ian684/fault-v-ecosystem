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
PROOF = "prove-v2-20261222T172639Z-f405d3ec"


def read(run):
    folder = ROOT / "evidence" / run
    receipt = json.loads((folder / "receipt.json").read_bytes())
    if receipt["exit"]:
        raise ValueError(f"unsuccessful demo evidence: {run}")
    return folder, receipt


RECORDING = ("k6-studio-recording-20261222T065504Z-bf7b9d0e", "scenario-d.webp")


def v2_results():
    """2.0 numbers for the showcase, through the same cross-checked readers as the Studio panels."""
    import serve
    board, stress, research = serve.v2_report(serve.V2_TARGET), serve.archived_board_report(), serve.scenario_d_report()
    speech, ecg = research["g10_board"], research["g10b"]
    verdict = {"SUPPORTED": "成立", "NOT_SUPPORTED": "不成立"}
    hyp = ecg["accuracy"]["classes"].index("HYP")
    row = ecg["accuracy"]["confusion"]["ecg5_flat"][hyp]
    return {
        "receipts": {"v2_board": board["board"]["run"], "g8": stress["run_id"], "g10": speech["run"],
                     "g10b": ecg["runs"]["board"], "g10b_accuracy": ecg["runs"]["accuracy"]},
        "v2_cases": f"{board['board']['passed']}／{board['board']['total']}",
        "g8_windows": stress["normal"]["distinct_windows"], "g8_minutes": int(stress["sustained"]["wall_seconds"] // 60),
        "g8_mismatches": stress["class_mismatches"] + stress["logit_mismatches"],
        "g10_hops": sum(speech["hops"].values()), "g10_ratio": f"{speech['pair']['median']:.3f}",
        "g10_r03": verdict[speech["r03"]],
        "ecg_windows": ecg["board"]["x"]["distinct_full_windows"], "ecg_records": ecg["board"]["x"]["records"],
        "ecg_mismatches": ecg["board"]["x"]["class_mismatches"] + ecg["board"]["x"]["logit_mismatches"],
        "ecg_accuracy": f"{100 * ecg['accuracy']['int8_acc']:.1f}%",
        "ecg_reuse": f"{ecg['rows']['G10b-R']['pair']['median']:.1f}", "ecg_r": verdict[ecg["rows"]["G10b-R"]["verdict"]],
        "ecg_joint": f"{ecg['board']['pair']['median']:.3f}",
        "ecg_j": verdict[ecg["rows"]["G10b-J"]["verdict"]], "ecg_hyp": f"{row[hyp]}／{sum(row)}",
    }


def compiler_results():
    """What the DOT4 engine and the proof (ADR 0054, 0051) add to FaultCC, with their receipts."""
    from compiler import ENGINE_RUN, engine_cycles
    speech, _, speech_before = engine_cycles("kws10_primary_flat")
    cycles, = speech["windows"]
    _, proof = read(PROOF)
    return {
        "receipts": {"engine": ENGINE_RUN[0], "proof": PROOF},
        "bearing_cycles": engine_cycles("pu3_gap")[0]["windows"][0],
        "speech_cycles": cycles, "speech_before": speech_before, "speech_faster": f"{speech_before / cycles:.1f}",
        "speech_seconds": f"{cycles / 25e6:.3f}",
        "proof_records": sum(record["result"] == "PROVEN" for record in proof["records"]),
        "proof_flips": sum(proof["flips"].values()), "proof_differs": proof["flips"]["DIFFERS"],
        "proof_undecided": proof["flips"]["NOT_PROVEN"], "proof_unaffected": proof["flips"]["PROVEN"],
    }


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
    _, models = read(INTEGRATION_B)
    _, workload = read(INTEGRATION_C)
    data = {
        "wave": rtl_id, "target": rtl["target"], "hardware": rtl["hardware_commit"],
        "wave_hash": audit["actual_rtl"]["waveform_sha256"], "boots": len(rtl["rtl_observations"]),
        "snapshot": signal, "runtime_receipt": RUNTIME,
        "runtime_tasks": runtime["checked_non_ai_dispatches"], "runtime_dots": runtime["independently_checked_dot_jobs"],
        "model_integration_receipt": INTEGRATION_B, "workload_integration_receipt": INTEGRATION_C,
        "full_models": len(models["models"]),
        "model_boots": sum(len(model["rtl_boots"]) for model in models["models"].values()),
        "joint_inputs": sum(task["joint_inputs"] for task in workload["tasks"]["classifier_tasks"]),
        "non_ai_dispatches": workload["tasks"]["non_ai_dispatches_per_boot"],
        "runtime_cycles": runtime["kernel_cycles"][0], "compiler": compiler_results(), "v2": v2_results(),
    }
    payload = "window.FAULT_V_DEMO = " + json.dumps(data, ensure_ascii=True, indent=2) + ";\n"
    (DIST / "evidence.js").write_text(payload, encoding="ascii", newline="\n")
    recording, name = RECORDING
    movie = (ROOT / "evidence" / recording / name).read_bytes()
    if sha256(movie).hexdigest() != read(recording)[1]["files_sha256"][name]:
        raise ValueError("the recording does not match its receipt")
    (DIST / name).write_bytes(movie)
    print(sha256(payload.encode("ascii")).hexdigest())


if __name__ == "__main__":
    main()
