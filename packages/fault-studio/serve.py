"""Serve the local demo with a bounded live FaultDebug waveform check."""
import argparse
from hashlib import sha256
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
from secrets import compare_digest, token_urlsafe
import subprocess
import sys
import re
from urllib.parse import urlsplit
from uuid import uuid4

from refresh_demo import COMPILE, DIST, INTEGRATION_B, INTEGRATION_C, ROOT, RUNTIME, WAVE, read
from compiler import (MODELS, NETWORKS, OS_JOB, SOURCE_JOB, TARGET, V2_NETWORK_JOB, V2_SOURCE_JOB, WORKSPACE_JOB,
                      BuildJobs, checked)
from workspace import workspace_snapshot, workspace_sources
from sweep_report import verified_sweep

DEBUG = "k5-debug-20261204T101305Z-0f0947e7"
TRANSPORT_RUN = "k8-scenario-a-v1-20261204T121247Z-724fc8bf"
TRANSPORT_RECEIPT_HASH = "dde7c426546054ea61cfd0e56ceda82f23d8b0654f0277a1eb0fe263ec66641f"
G8_RUN = "k8-g8-board-audit-20261207T035848Z-d94c4f0d"
G8_RECEIPT_SHA256 = "807d728f56ed0044d41ca316116ce9cbaeb7999ab2561192433dd89fbae60726"
SCHEDULE_RUN = "k4-os-wait-audit-20261207T042106Z-1ff9407c"
SCHEDULE_DIGEST = "46d495b6deaadd4d24ff884ca0eca55c11df8f5873d19b28ef64e88156c0a49d"
G10_SIM = ("k5-g10-audit-20261212T062506Z-794d17ec",
           "cefb477364b424eb951256655509dd03a13443d0e5b2ac9337a123db3a02bb6a")
G10_BOARD = ("k8-g10-board-audit-20261212T145559Z-e9875c7f",
             "889eb3d51313783f896913e297e1f300da168efc2c35ccef6f17cc6706684960")
# The archived board receipt binds this build and cell in its scope and bundle identities.
G10_BOARD_BUILD = "K4_50"
G10_BOARD_CELL = {"model": "kws10_primary_flat", "hop": 256}
# G10b (O07, PTB-XL ECG, hardware ADR-0037): SIM recompute, fold-10 accuracy, board audit, LAB11 overhead audit.
G10B = {
    "sim": ("k5-g10b-audit-20261221T111136Z-1d95988b",
            "4742038eea8afbdb545254ad3b1dbb24f408aab1f454671ad1372db29c823ae8"),
    "accuracy": ("k5-g10b-accuracy-20261221T123512Z-29503649",
                 "5e9c65af2b7374fbf3216f719d99a624fdda9d88483b557d6225b7466c4061a3"),
    "board": ("k8-g10b-board-audit-20261221T130748Z-0c4e47f1",
              "1e10f5d4b892c55e984609d039f9b61af1940380308d2e531d9f65562d4a96cb"),
    "overhead": ("k8-lab11-overhead-audit-20261221T141803Z-cf7cb45b",
                 "278daca547e09b196be3ede01f45e909c060f630d3dbf4bb16d2ba45b5243a3f"),
}


def g10b_report():
    receipts = {}
    for part, (run, digest) in G10B.items():
        folder = ROOT / "evidence" / run
        receipt = json.loads(checked(folder / "receipt.json", digest))
        if receipt["exit"] != 0 or receipt["run_id"] != run or receipt.get("problems"):
            raise ValueError("G10b audit receipt did not pass")
        for name, checksum in receipt.get("files_sha256", {}).items():
            checked(folder / name, checksum)
        receipts[part] = receipt
    sim, acc, board, overhead = (receipts[k] for k in ("sim", "accuracy", "board", "overhead"))
    primary = sim["primary"]
    j_sim = primary["G10b-J_B7_over_B10"]
    pair = board["pair_B7_over_B10_board"]
    x = board["g10b_x"]
    bundles = board["bundles"]
    if (pair["median"] != j_sim["median"] or pair["verdict"] != sim["verdicts"]["G10b-J"]
            or x["class_mismatches"] or x["logit_mismatches"] or x["verdict"] != "SUPPORTED"
            or any(bundles[c]["sim_l2_differing"] for c in ("B10", "B7"))
            or not sim["b10_primary_exact"] or not acc["models"]["ecg5_flat"]["primary"]):
        raise ValueError("G10b results disagree across the audit receipts")
    flat = acc["models"]["ecg5_flat"]
    for model in acc["models"].values():
        matrix = model["confusion_matrix"]
        if (sum(map(sum, matrix)) != model["windows"]
                or sum(row[i] for i, row in enumerate(matrix)) != round(model["int8_acc"] * model["windows"])):
            raise ValueError("G10b confusion matrix disagrees with its accuracy")
    return {
        "hardware_commit": sim["hardware_commit"], "board_commit": board["upstream_commit"],
        "records": sim["records"], "status_counts": sim["status_counts"], "units": len(sim["registered_units"]),
        "rows": {"G10b-R": {"pair": primary["G10b-R_B6_over_B10"], "verdict": sim["verdicts"]["G10b-R"]},
                 "G10b-J": {"pair": j_sim, "verdict": sim["verdicts"]["G10b-J"]}},
        "accuracy": {"dataset": acc["dataset"]["version"], "records": acc["records"], "patients": acc["patients"],
                     "windows": flat["windows"], "int8_acc": flat["int8_acc"],
                     "ci95": flat["int8_acc_ci95_patient_bootstrap"], "macro_f1": flat["int8_macro_f1"],
                     "classes": acc["classes"],
                     # Rows are the labelled class, columns the predicted class.
                     "confusion": {name: model["confusion_matrix"] for name, model in acc["models"].items()}},
        "board": {"bit_sha256": board["bit_sha256"], "fclk0_mhz": bundles["B10"]["fclk0_mhz"],
                  "hops": {c: bundles[c]["hops_exact"] for c in ("B10", "B7", "B6")},
                  "sim_l2_equal": {c: bundles[c]["sim_l2_equal"] for c in ("B10", "B7")},
                  "pair": pair, "x": x},
        "overhead": {"ecg_cells": overhead["counts"]["ecg"]["ok_with_overhead"],
                     "ecg_hops": overhead["counts"]["ecg"]["hops"],
                     "speech_cells": overhead["counts"]["speech"]["ok_with_overhead"],
                     "report_values": overhead["report_values_compared"]},
        "runs": {part: run for part, (run, _) in G10B.items()},
    }


def scenario_d_report():
    def read_audit(run, digest):
        folder = ROOT / "evidence" / run
        receipt = json.loads(checked(folder / "receipt.json", digest))
        if receipt["exit"] != 0 or receipt["run_id"] != run:
            raise ValueError("Scenario D audit receipt did not pass")
        artifacts = {name: checked(folder / name, checksum)
                     for name, checksum in receipt["files_sha256"].items()}
        return receipt, artifacts

    g6, _ = read_audit("k8-g6-policy-audit-20261207T090757Z-cf0975cf",
                       "18fbd4deedb87e899c5f0be851062432852248c4e7fda57be64af92217038161")
    g7, files = read_audit("k8-g7-dse-audit-20261207T090349Z-628db0de",
                          "7281652e779c4291028374ba8776371f90d5fd63bd1e6a6aeec8bc804a02a2eb")
    design = json.loads(files["recomputed.json"])
    if len(design["valid"]) != g7["valid_count"] or design["frontier"] != g7["pareto_ids"]:
        raise ValueError("Scenario D FPGA design results disagree with audit receipt")
    g10, files = read_audit(*G10_SIM)
    summary = json.loads(files["summary.json"])
    pairs = {tuple(pair["key"]): pair for pair in json.loads(files["pairs.json"])}
    exact = sum("median" in pair for pair in pairs.values())
    if (g10["records"] != summary["n_runs"] or g10["status_counts"] != summary["status_counts"]
            or len(pairs) != g10["pairs_checked"] or exact != g10["pairs_with_numeric_median"]
            or g10["worst_ci_endpoint_difference"] != 0):
        raise ValueError("Scenario D G10 results disagree with audit receipt")

    board, files = read_audit(*G10_BOARD)
    audited = json.loads(files["audit.json"])
    configs = board["configs"]
    if ({key: value for key, value in audited.items() if key != "files_sha256"}
            != {key: value for key, value in board.items() if key != "files_sha256"}
            or board["problems"] or not board["hardware_pair_matches"]
            or any(configs[name]["sim_l2_differing"] for name in ("B10", "B7"))):
        raise ValueError("Scenario D G10 board results disagree with audit receipt")
    if board["sim_source"] != g10["run_id"]:
        raise ValueError("Scenario D G10 board SIM source differs from the loaded SIM audit")

    rows = {}
    for rule in ("R01", "R02", "R03", "R05"):
        original = summary["rows"][rule]["pair"]
        key = tuple(original[field] for field in ("base", "cand", "model", "hop", "metric"))
        rows[rule] = {"pair": pairs[key], "verdict": g10["verdicts"][rule]}
    return {
        "policy": {"run": g6["run_id"], "commit": g6["upstream_summary_commit"], "schemes": g6["schemes"]},
        "fpga": {"run": g7["run_id"], "commit": g7["upstream_commit"],
                 "total": g7["candidate_count"], **design},
        "g10": {"run": g10["run_id"], "hardware_commit": g10["hardware_commit"],
                "evidence_level": g10["evidence_level"], "records": summary["n_runs"],
                "status_counts": summary["status_counts"], "pairs_checked": len(pairs),
                "pairs_matched_exactly": exact, "pairs_without_numeric_result": len(pairs) - exact,
                "rows": rows, "r04": {"verdict": g10["verdicts"]["R04"],
                                     "utilization_verdict": g10["verdicts"]["R04_utilization"],
                                     "pareto_verdict": g10["verdicts"]["R04_pareto"],
                                     "fed_utilization": g10["primary"]["R04_fed_utilization"]},
                "mac_per_hop": g10["primary"]["R05_mac_median_per_hop"]},
        "g10_board": {"run": board["run_id"], "hardware_commit": board["upstream_commit"],
                      "evidence_level": board["evidence_level"], "board": board["board"],
                      "build": G10_BOARD_BUILD, "bit_sha256": board["bit_sha256"], "cell": G10_BOARD_CELL,
                      "hops": {name: configs[name]["hops_exact"] for name in ("B10", "B7", "B6")},
                      "sim_l2_equal": {name: configs[name]["sim_l2_equal"] for name in ("B10", "B7")},
                      "pair": board["pair_B7_over_B10"], "r03": board["r03_on_board"]},
        "g10b": g10b_report(),
    }


def release_report(specification):
    """Release progress, computed from the ledger and evidence on each request; never a stored count."""
    sys.path.insert(0, str(ROOT / "packages/fault-lab"))
    from release_check import preflight
    report = preflight(ROOT, specification, TARGET, lambda raw: sha256(raw).hexdigest(), json.loads, explained=True)
    return {key: report[key] for key in ("status", "status_counts", "evidence_receipts_verified", "explanation")}


def archived_board_report():
    folder = ROOT / "evidence" / G8_RUN
    receipt = json.loads(checked(folder / "receipt.json", G8_RECEIPT_SHA256))
    raw = json.loads(checked(folder / "audit.json", receipt["files_sha256"]["audit.json"]))
    if (receipt["exit"] != 0 or receipt["evidence_level"] != "BOARD_RECORD_REVIEW"
            or receipt != {**raw, "files_sha256": receipt["files_sha256"]}):
        raise ValueError("archived board audit does not match the pinned receipt")
    return {key: receipt[key] for key in ("run_id", "evidence_level", "board", "upstream_commit", "normal",
                                          "sustained", "replays", "class_mismatches", "logit_mismatches")}


def scheduler_report(target):
    evidence = ROOT / "evidence"
    audit = json.loads(checked(evidence / SCHEDULE_RUN / "receipt.json", SCHEDULE_DIGEST))
    if audit["exit"] != 0 or audit["evidence_level"] != "SIM":
        raise ValueError("unexpected scheduler evidence status")
    rows = []
    for mix, policies in audit["mixes"].items():
        for policy, record in policies.items():
            folder = evidence / record["run_id"]
            receipt = json.loads(checked(folder / "receipt.json", record["receipt_sha256"]))
            if (receipt["exit"] != 0 or receipt["hardware_commit"] != target["hardware_commit"]
                    or receipt["mix"] != mix or receipt["policy"] != policy):
                raise ValueError("scheduler capture identity differs")
            for name in ("rtl/verilator-run.stdout", "faultsim-schedule.json"):
                checked(folder / name, receipt["files_sha256"][name])
            for task, waits in record["ready_wait_dispatches"].items():
                rows.append({"mix": mix, "policy": policy, "task": task, **waits})
    return {"source": audit["run_id"], "evidence_level": audit["evidence_level"], "rows": rows}


def physical_fifo_receipt(run, digest):
    source = ROOT / "evidence" / run / "receipt.json"
    return run_cli(cli_command("debug", "board-profile", str(source), "--receipt-sha256", digest))


def v2_profile_report():
    """Offline 2.0 board trace profile (DBG05): OUT_TS cycles per hop, per boot, beside the RTL bench."""
    run, digest = V2_RECEIPTS["board"]
    return run_cli(cli_command("debug", "board-profile-v2", str(ROOT / "evidence" / run / "receipt.json"),
                               "--receipt-sha256", digest, "--rtl-evidence", str(ROOT / "evidence" / V2_RECEIPTS["nn"][0])))


def physical_scenario_report():
    return physical_fifo_receipt("k8-k4-physical-a-20261207T061638Z-3625f0ff",
                                 "1ca195a9cadbd9d9aa188d8811d1c67b358d72b0c30e9f393411d99e7c91f02f")


def physical_runtime_report():
    workload = physical_fifo_receipt("k8-k4-physical-c-20261207T064515Z-7c1e97df",
                                     "3a423797e977614f6954f661a66dcb2e1adffb5cd90de696a3f05c41db730e14")
    recovery = physical_fifo_receipt("k8-k4-physical-c-20261207T064802Z-21ba805b",
                                     "40aca15826609251c6b04bd4ecb27315c9f2904e5d1df29020ad7e155ea08899")
    if any(workload["board"][key] != recovery["board"][key] for key in ("id", "candidate", "params")):
        raise ValueError("cooperative workload and recovery have different physical targets")
    return {"evidence_level": "BOARD_MEASURED", "target": "PYNQ-Z2 K4_75", "workload": workload, "recovery": recovery}


def physical_model_reports():
    pins = (
        ("k8-k4-physical-b-20261207T063605Z-1ae4f8dd",
         "b011e17b5c1daba64ca8f6882f5b43e6569ae0bfde245034e6c6d305f5987a01", "kws10_primary_flat"),
        ("k8-k4-physical-b-20261207T063350Z-0b2fc460",
         "81eda3392c893fe7b1d83950d47fc12cde58aac1b54389454931635066abecaf", "pu3_gap"),
    )
    reports = []
    for run, digest, model in pins:
        root = ROOT / "evidence" / run
        receipt = json.loads(checked(root / "receipt.json", digest))
        trace = checked(root / "physical.jsonl", receipt["files_sha256"]["physical.jsonl"])
        events = [json.loads(record) for record in trace.splitlines()]
        sequence = ["begin", "identity", "input", "fifo", "boot", "input", "fifo", "boot", "end"]
        if (receipt["exit"] != 0 or receipt["evidence_level"] != "BOARD_MEASURED" or receipt["model"] != model
                or [row["event"] for row in events] != sequence or events[-1]["ok"] is not True
                or [events[3], events[6]] != receipt["fifo"] or [events[4], events[7]] != receipt["boots"]):
            raise ValueError("board model receipt differs from its raw records")
        boots = []
        for input_row, fifo in ((events[2], events[3]), (events[5], events[6])):
            *logits, category, _ = [word for _, word in fifo["entries"]]
            boots.append({"logits": [word if word < 2**31 else word - 2**32 for word in logits],
                          "class": category, "words": input_row["consumed"], "crc": fifo["crc"]})
        reports.append({"model": model, "run_id": run, "boots": boots})
    return {"evidence_level": "BOARD_MEASURED", "target": "PYNQ-Z2 K4_75", "models": reports}


V2_RECEIPTS = {
    "sdk": ("k7-v2-sdk-20261210T100039Z-d0888f1b", "90ba72336fdf2f4efec75695eeee0f06c17ed8c4ced382ceb732d09ab5267948"),
    "nn": ("k7-v2-nn-20261210T102409Z-03684fef", "5160362a70f4c18b98ed9f084ebe1ac257391468c4b6d14469cd460de28c9581"),
    "os": ("k7-v2-os-20261210T101504Z-d1e484bb", "c838644f2344e8ed5158189d5d5917b58eea87cc21a860ab93d50fdd0fc07c1b"),
    "mutations": ("k7-v2-mutations-20261210T103218Z-09f35889",
                  "820dad557f789f0108734c16e7a54453a67e64bae78fe7a2d3890070794102ed"),
    "board": ("k7-v2-board-20261210T115444Z-447ef5c5", "7a904dbe56e57b828c6d4177b6ecc2646e353df2a3506de5b0b0fbdb88bbee14"),
}


def board_cell(case):
    """One board case as shown in the panel: per-boot hop agreement (NN) or per-boot match, and the audit verdict."""
    boots = [b.get("hops_matching_reference", b.get("matches_oracle", b.get("markers_match"))) for b in case["boots"]]
    return {"boots": boots, "verdict": case["verdict"]}


def v2_report():
    """Hash-checked summary of the 2.0 RTL and board evidence; the target is labelled with its lock status."""
    lock = json.loads((ROOT / "contracts/target.lock.json").read_bytes())
    entry = next(item for item in lock["v2_targets"] if item["id"] == "fv2-pynq-k4_75")
    # The status shown is the one the CLI accepts: the lock and its activation evidence are re-verified first.
    sys.path.insert(0, str(ROOT))
    from fv import verify_v2_targets
    if verify_v2_targets(None)[entry["id"]]["status"] != entry["status"]:
        raise ValueError("2.0 lock status could not be verified")
    loaded = {}
    for key, (run, digest) in V2_RECEIPTS.items():
        data = json.loads(checked(ROOT / "evidence" / run / "receipt.json", digest))
        if (data["exit"] != 0 or data.get("contract_sha256") != entry["contract_sha256"]
                or data.get("hardware_commit") != entry["hardware_commit"]):
            raise ValueError(f"2.0 receipt {run} is not a passing receipt for the locked target")
        loaded[key] = data
    nn, os_, mut, board = loaded["nn"], loaded["os"], loaded["mutations"], loaded["board"]
    if board["evidence_level"] != "BOARD_MEASURED" or board["target"] != entry["id"]:
        raise ValueError("2.0 board receipt is not a board run on the locked target")
    return {"verified": True, "target": entry["id"], "status": entry["status"], "evidence_level": "BOARD_MEASURED",
            "hardware_commit": entry["hardware_commit"],
            "board": {"run": V2_RECEIPTS["board"][0], "passed": sum(c["verdict"] == "PASS" for c in board["cases"].values()),
                      "total": len(board["cases"]), "cases": {name: board_cell(c) for name, c in board["cases"].items()}},
            "sdk": {"run": V2_RECEIPTS["sdk"][0], "boots": [b["matches_oracle"] for b in loaded["sdk"]["rtl_boots"]],
                    "registers": loaded["sdk"]["registers"]},
            "nn": {"run": V2_RECEIPTS["nn"][0],
                   "cases": [{"case": case, "variant": item["firmware_variant"], "hops": item["hops"],
                              "matching": [b["hops_matching_reference"] for b in item["boots"]]}
                             for case, item in nn["models"].items()]},
            "os": {"run": V2_RECEIPTS["os"][0], "cases": {case: item["verdict"] for case, item in os_["cases"].items()},
                   "job_hal": os_["job_hal"]["decision"]},
            "mutations": {"run": V2_RECEIPTS["mutations"][0], "killed": mut["killed"], "total": len(mut["mutants"])}}


def cli_command(*args):
    return [sys.executable, "-B", str(ROOT / "fv.py"), *args]


def run_cli(command):
    return json.loads(subprocess.run(command, capture_output=True, check=True, timeout=12).stdout)


def benchmark_report():
    run = "k5-bench-validation-20261207T044014Z-93778959"
    folder = ROOT / "evidence" / run
    receipt = json.loads(checked(folder / "receipt.json",
                                 "0777c82d8d47c02cddfd1584c01653dc30b80b8e1bdc6ee6166570993d7ee753"))
    names = ("round_robin.json", "priority_aging.json")
    for name in (*names, "round_robin-profile.json", "priority_aging-profile.json"):
        checked(folder / name, receipt["files_sha256"][name])
    report = run_cli(cli_command("lab", "bench", *(str(folder / name) for name in names)))
    if receipt["exit"] != 0 or report != receipt["real_pair"]:
        raise ValueError("benchmark no longer matches its archived raw inputs")
    return {**report, "source": run, "evidence_level": "SIM"}


def exercise_transport():
    source = ROOT / "evidence" / TRANSPORT_RUN
    receipt = source / "receipt.json"
    recorded = json.loads(checked(receipt, TRANSPORT_RECEIPT_HASH))
    firmware = source / "app/firmware.fvp"
    checked(firmware, recorded["package_sha256"])
    work = ROOT / ".tooling" / "studio-transport"
    work.mkdir(parents=True, exist_ok=True)
    bundle = work / uuid4().hex
    prepare = run_cli(cli_command("board", "prepare", "--target", TARGET,
                                  "--firmware", str(firmware), "--bundle", str(bundle)))
    return run_cli(cli_command("board", "ingest", "--target", TARGET, "--bundle", str(bundle),
                               "--manifest-sha256", prepare["manifest_sha256"], "--receipt", str(receipt),
                               "--receipt-sha256", TRANSPORT_RECEIPT_HASH, "--raw-log", str(source / "rtl/xsim.stdout")))


class Studio(SimpleHTTPRequestHandler):
    static_routes = {"/", "/index.html", "/showcase.html", "/style.css", "/evidence.js", "/studio.js", "/build.js", "/report.js",
                     "/scenario-d.webp"}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=DIST, **kwargs)

    def respond(self, value, status=200):
        payload = json.dumps(value, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(payload)

    def local_host(self):
        port = self.server.server_port
        return self.headers.get("Host") in (f"127.0.0.1:{port}", f"localhost:{port}")

    def do_GET(self):
        if not self.local_host():
            self.send_error(403)
            return
        route = urlsplit(self.path).path
        if route == "/api/health":
            self.respond({"service": "faultstudio-local", "waveform_check": True, "compiler_jobs": True,
                          "rtl_report": True, "ppa_available": self.server.hardware is not None,
                          "session_token": self.server.session_token})
        elif route == "/api/target":
            self.respond(self.server.target)
        elif route == "/api/workspace":
            folders = []
            for ident, folder in self.server.workspaces.items():
                try:
                    folders.append({"id": ident, "name": folder.name, "sources": workspace_sources(folder)})
                except OSError:
                    folders.append({"id": ident, "name": folder.name, "sources": [], "error": "unreadable"})
            self.respond({"project": "Fault-V Ecosystem", "targets": list(self.server.targets.values()),
                          "workspaces": folders})
        elif match := re.fullmatch(r"/api/targets/([a-z0-9-]+)", route):
            if match[1] in self.server.targets:
                self.respond(self.server.targets[match[1]])
            else:
                self.send_error(404)
        elif route == "/api/archived-board-report":
            try:
                self.respond(archived_board_report())
            except (OSError, ValueError, KeyError):
                self.respond({"verified": False}, status=422)
        elif route == "/api/physical-scenario-c":
            try:
                self.respond(physical_runtime_report())
            except (OSError, ValueError, KeyError, subprocess.SubprocessError):
                self.respond({"verified": False}, status=422)
        elif route == "/api/physical-scenario-b":
            try:
                self.respond(physical_model_reports())
            except (OSError, ValueError, KeyError):
                self.respond({"verified": False}, status=422)
        elif route == "/api/physical-scenario-a":
            try:
                self.respond(physical_scenario_report())
            except (OSError, ValueError, KeyError, subprocess.SubprocessError):
                self.respond({"verified": False}, status=422)
        elif route == "/api/benchmark":
            try:
                self.respond(benchmark_report())
            except (OSError, ValueError, KeyError, subprocess.SubprocessError):
                self.respond({"verified": False}, status=422)
        elif route == "/api/scheduler":
            try:
                self.respond(scheduler_report(self.server.target))
            except (OSError, ValueError, KeyError):
                self.respond({"verified": False}, status=422)
        elif route == "/api/sweep":
            try:
                self.respond(verified_sweep())
            except (OSError, ValueError, KeyError):
                self.respond({"verified": False}, status=422)
        elif route == "/api/v2":
            try:
                self.respond(v2_report())
            except (OSError, ValueError, KeyError, StopIteration):
                self.respond({"verified": False}, status=422)
        elif route == "/api/v2-profile":
            try:
                self.respond(v2_profile_report())
            except (OSError, ValueError, KeyError, subprocess.SubprocessError):
                self.respond({"verified": False}, status=422)
        elif route == "/api/scenario-d":
            try:
                self.respond(scenario_d_report())
            except (OSError, ValueError, KeyError):
                self.respond({"verified": False}, status=422)
        elif route == "/api/release":
            try:
                self.respond(release_report(self.server.specification))
            except (OSError, ValueError, KeyError):
                self.respond({"verified": False}, status=422)
        elif match := re.fullmatch(r"/api/builds/([0-9a-f]{32})(?:/(.*))?", route):
            self.build_output(*match.groups())
        elif route in self.server.receipts:
            self.respond(self.server.receipts[route])
        elif route in self.static_routes:
            super().do_GET()
        else:
            self.send_error(404)

    def do_HEAD(self):
        if not self.local_host():
            self.send_error(403)
        elif urlsplit(self.path).path in self.static_routes:
            super().do_HEAD()
        else:
            self.send_error(404)

    def do_POST(self):
        if not self.local_host():
            self.send_error(403)
            return
        model = self.path.removeprefix("/api/build/")
        is_build = self.path.startswith("/api/build/") and (model in MODELS or model in NETWORKS or model in (SOURCE_JOB, OS_JOB, V2_SOURCE_JOB, V2_NETWORK_JOB))
        workspace_build = re.fullmatch(r"/api/build/workspace/(w[0-9]{1,2})/([A-Za-z0-9_-]{1,64}\.c)", self.path)
        is_report = self.path == "/api/rtl-report"
        is_ppa = self.path == "/api/ppa"
        is_transport = self.path == "/api/rtl-transport"
        is_doctor = self.path == "/api/doctor"
        cancel = re.fullmatch(r"/api/builds/([0-9a-f]{32})/cancel", self.path)
        sim = re.fullmatch(r"/api/builds/([0-9a-f]{32})/simulate", self.path)
        if ((not is_build and not workspace_build and not is_report and not is_ppa and not is_doctor and not is_transport and not cancel
             and not sim and self.path not in self.server.commands)
                or self.headers.get("Content-Length", "0") != "0"
                or self.headers.get("Transfer-Encoding") is not None
                or self.headers.get("Sec-Fetch-Site", "same-origin") not in ("same-origin", "none")):
            self.send_error(400)
            return
        origin = self.headers.get("Origin")
        token = self.headers.get("X-FaultStudio-Session", "")
        if ((origin is not None and origin != f"http://{self.headers['Host']}")
                or not token.isascii() or not compare_digest(token, self.server.session_token)):
            self.send_error(403)
            return
        if workspace_build:
            folder = self.server.workspaces.get(workspace_build[1])
            try:
                if folder is None:
                    raise ValueError("unknown workspace")
                source = workspace_snapshot(folder, workspace_build[2])
            except (OSError, ValueError):
                self.respond({"error": "This workspace source cannot be built"}, 404)
                return
            source["workspace"] = workspace_build[1]
            result = self.server.builds.start(WORKSPACE_JOB, source)
            if result is None:
                self.respond({"error": "FaultCC is busy"}, 409)
            else:
                self.respond(result, 202)
            return
        if is_build:
            result = self.server.builds.start(model)
            if result is None:
                self.respond({"error": "FaultCC is busy"}, 409)
            else:
                self.respond(result, 202)
            return
        if cancel:
            accepted = self.server.builds.cancel(cancel[1])
            self.respond({"accepted": accepted is True}, 404 if accepted is None else 202 if accepted else 409)
            return
        try:
            if sim:
                job = self.server.builds.get(sim[1])
                if job is None or job["status"] != "passed" or job["verification_scope"] not in ("SDK_SOURCE", "SDK_WORKSPACE_SOURCE"):
                    self.send_error(404)
                    return
                package = ROOT / "evidence" / job["receipt"] / "firmware.fvp"
                checked(package, job["package_sha256"])
                if job["verification_scope"] == "SDK_WORKSPACE_SOURCE":
                    report = run_cli(cli_command("sim", "run", str(package), "--target", TARGET, "--max-steps", "100000"))
                    self.respond({"source": "FaultSim", "package_sha256": job["package_sha256"], "result": report})
                    return
                report = run_cli(cli_command("sim", "run", str(package), "--target", TARGET, "--max-steps", "1024"))
                if report["output"] != {"gpio_out": 14, "uart_data": 65, "program_status": 1}:
                    raise ValueError("Scenario A package did not produce the expected device outputs")
                self.respond({"source": "FaultSim", "package_sha256": job["package_sha256"], "result": report})
                return
            if is_transport:
                self.respond(exercise_transport())
                return
            if is_doctor:
                host = run_cli(cli_command("doctor", "--json"))
                tools = host["tools"]["wsl_tools"] if host["host"] == "win32" else host["tools"]
                packages = "import json, numpy, onnx; print(json.dumps({'numpy':numpy.__version__,'onnx':onnx.__version__}))"
                try:
                    compiler = run_cli([self.server.builds.python, "-B", "-c", packages])
                except (OSError, ValueError, subprocess.SubprocessError):
                    compiler = None
                self.respond({"target": self.server.target["id"], "host": host["host"],
                              "gcc": tools["riscv64-unknown-elf-gcc"]["exit"] == 0,
                              "git": host["tools"]["git"]["exit"] == 0, "compiler_requirements": compiler})
                return
            if is_ppa:
                if self.server.hardware is None:
                    self.respond({"error": "Local hardware checkout is not configured"}, 409)
                    return
                audit = run_cli(cli_command("lab", "ppa", "--hardware", str(self.server.hardware)))
                if audit["hardware_commit"] != self.server.target["hardware_commit"]:
                    raise ValueError("PPA report target digest mismatch")
                self.respond({"evidence": audit["evidence_level"], "rows": audit["verified_fields"],
                              "die_area_um2": audit["metrics"]["area_um2"]["die__area"],
                              "clock_MHz": audit["clock_MHz"], "sram_macros": audit["sram_macros"]})
                return
            if is_report:
                runtime, checksum = self.server.report
                checked(runtime, checksum)
                tasks = run_cli(cli_command("os", "tasks", str(runtime)))
                profile = run_cli(cli_command("debug", "profile", str(runtime)))
                if profile["hardware_commit"] != self.server.target["hardware_commit"]:
                    raise ValueError("RTL report target digest mismatch")
                self.respond({"target": self.server.target["id"], "evidence": "recorded_rtl",
                              "tasks": tasks, "profile": profile})
                return
            command, artifact, digest = self.server.commands[self.path]
            checked(artifact, digest)
            result = run_cli(command)
            if self.path == "/api/verify-waveform":
                if result != self.server.wave:
                    raise ValueError("the new VCD parse differs from the verified snapshot")
                self.respond({"verified": True, "backend": "FaultDebug", "changes": len(result["changes"])})
            else:
                self.respond({"verified": True, "backend": "FaultSim", "retirements": result["retirements"],
                              "halt": result["halt"], "gpio": result["output"]["gpio_out"],
                              "dma_transactions": len(result["dma_transactions"])})
        except (KeyError, OSError, ValueError, subprocess.SubprocessError):
            self.respond({"verified": False}, status=422)

    def build_output(self, job_id, name):
        job = self.server.builds.get(job_id)
        if job is None:
            self.send_error(404)
            return
        if name is None:
            self.respond(job)
            return
        if job["status"] != "passed":
            self.send_error(409)
            return
        try:
            if name == "debug":
                if job["verification_scope"] != "FaultSim":
                    self.send_error(404)
                    return
                self.respond(self.server.builds.debug(job))
            elif name in job["artifacts"]:
                path = ROOT / "evidence" / job["receipt"] / name
                raw = checked(path, job["artifacts"][name])
                self.send_response(200)
                self.send_header("Content-Type", "application/octet-stream")
                self.send_header("Content-Disposition", f'attachment; filename="{path.name}"')
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)
            else:
                self.send_error(404)
        except (KeyError, OSError, ValueError, subprocess.SubprocessError):
            self.respond({"error": "Unable to verify the build output"}, 422)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--port", type=int, default=8766)
    cli.add_argument("--compiler-python", type=Path, default=Path(sys.executable))
    cli.add_argument("--hardware", type=Path)
    cli.add_argument("--spec", type=Path, help="the frozen specification, to check the acceptance matrix itself")
    cli.add_argument("--compile-timeout", type=float, default=120)
    cli.add_argument("--workspace", type=Path, action="append", default=[],
                     help="allow C sources from this folder to be listed and built (repeatable, at most 16)")
    args = cli.parse_args()
    workspaces = {}
    for index, folder in enumerate(args.workspace):
        resolved = folder.resolve(strict=True)
        if not resolved.is_dir() or index >= 16:
            cli.error("--workspace must name at most 16 existing folders")
        workspaces[f"w{index}"] = resolved
    if not 0 < args.compile_timeout <= 300:
        cli.error("--compile-timeout must be >0 and <=300 seconds")
    wave_dir, audit = read(WAVE)
    rtl_id = audit["actual_rtl"]["run_id"]
    rtl_dir, _ = read(rtl_id)
    committed_wave = json.loads((wave_dir / "actual-rtl.stdout").read_bytes())
    vcd = rtl_dir / "waveform.vcd"
    command = [sys.executable, "-B", str(ROOT / "fv.py"), "debug", "waveform", str(vcd)]
    for name in committed_wave["signal_widths"]:
        command.extend(("--signal", name))
    debug_dir, debug = read(DEBUG)
    package = debug_dir / "firmware.fvp"
    sim = [sys.executable, "-B", str(ROOT / "fv.py"), "sim", "run", str(package),
           "--target", "fv1-asic-core", "--max-steps", "1024"]
    targets = {}
    for ident in (TARGET, "fv1-fpga-demo"):
        target = run_cli(cli_command("contract", "inspect", "--target", ident))
        targets[ident] = {key: target[key] for key in ("id", "hardware_commit", "capabilities", "boot_protocol")}
    runtime = read(RUNTIME)[0] / "receipt.json"
    with ThreadingHTTPServer(("127.0.0.1", args.port), Studio) as server:
        server.session_token = token_urlsafe(32)
        server.workspaces = workspaces
        server.wave = committed_wave
        server.specification = args.spec.resolve(strict=True) if args.spec else None
        server.hardware = args.hardware.resolve() if args.hardware else None
        server.report = (runtime, sha256(runtime.read_bytes()).hexdigest())
        server.targets = targets
        server.target = targets[TARGET]
        server.builds = BuildJobs(str(args.compiler_python.resolve()), args.compile_timeout)
        server.commands = {"/api/verify-waveform": (command, vcd, audit["actual_rtl"]["waveform_sha256"]),
                           "/api/run-simulator": (sim, package, debug["files_sha256"]["firmware.fvp"])}
        server.receipts = {f"/evidence/{run}/receipt.json": read(run)[1] for run in (rtl_id, RUNTIME, COMPILE, INTEGRATION_B, INTEGRATION_C, V2_RECEIPTS["board"][0], G8_RUN,
                           G10_BOARD[0], G10B["board"][0], G10B["accuracy"][0])}
        print(f"http://127.0.0.1:{server.server_port}/", flush=True)
        server.serve_forever()


if __name__ == "__main__":
    main()
