"""Check benchmark identity, timing boundaries and matched-run readiness."""
from collections import Counter
from hashlib import sha256
from random import Random
import re
from statistics import median, quantiles

LEVELS = {
    "rtl": {"SIM"},
    "board": {"BOARD_MEASURED"},
    "silicon": {"SILICON_MEASURED"},
    "synth": {"SYNTH"},
    "route": {"ROUTED"},
    "estimate": {"ASIC_ESTIMATED"},
}
UNITS = {"latency": {"cycles", "ns"}, "area": {"um2"}, "energy": {"pJ"}}
IDENTITIES = ("hardware_commit", "contract_sha256", "firmware_sha256", "model_sha256",
              "input_manifest_sha256", "preprocessing_sha256", "initial_state_sha256",
              "build_config_sha256")
CONDITIONS = ("precision", "output_contract", "memory_system", "node", "pvt",
              "clock_hz", "area_scope", "sram_accounting")
MATCH = ("boundary", "metric", "unit", "backend", "evidence_level", "model_sha256",
         "input_manifest_sha256", "preprocessing_sha256", "initial_state_sha256", *CONDITIONS)


def exact_int(value, minimum=0):
    return type(value) is int and value >= minimum


def verify_artifact(evidence, path):
    if (not isinstance(evidence, dict) or not isinstance(evidence.get("path"), str)
            or not isinstance(evidence.get("sha256"), str)):
        raise ValueError("missing benchmark artifact or plan")
    parent = path.resolve().parent
    artifact = (parent / evidence["path"]).resolve()
    if not artifact.is_relative_to(parent) or not artifact.is_file():
        raise ValueError("benchmark artifact or plan must exist inside the manifest directory")
    h = sha256()
    with artifact.open("rb") as stream:
        while chunk := stream.read(1 << 20):
            h.update(chunk)
    if h.hexdigest() != evidence["sha256"]:
        raise ValueError("benchmark artifact or plan hash mismatch")


def validate(report, path):
    if not isinstance(report, dict) or report.get("schema_version") != "fault-v-benchmark/1":
        raise ValueError("unsupported benchmark schema")
    for name in IDENTITIES:
        value = report.get(name)
        length = 40 if name == "hardware_commit" else 64
        if not isinstance(value, str) or re.fullmatch(f"[0-9a-f]{{{length}}}", value) is None:
            raise ValueError(f"missing or invalid identity: {name}")
    if report.get("boundary") not in ("L0", "L1", "L2", "L3", "L4"):
        raise ValueError("unsupported measurement boundary")
    if report.get("evidence_level") not in LEVELS.get(report.get("backend"), ()):
        raise ValueError("evidence level cannot be used with this backend")
    if report.get("unit") not in UNITS.get(report.get("metric"), ()):
        raise ValueError("metric and unit disagree")
    if report["metric"] == "area" and report["backend"] not in ("synth", "route", "estimate"):
        raise ValueError("area requires a synthesis, routing or estimation source")
    if report["metric"] == "latency" and report["backend"] not in ("rtl", "board", "silicon"):
        raise ValueError("measured latency requires an execution backend")
    if report["metric"] == "energy" and report["backend"] not in ("board", "silicon", "estimate"):
        raise ValueError("energy requires a measurement or estimation source")
    for name in CONDITIONS:
        value = report.get(name)
        if name == "clock_hz":
            if not exact_int(value, 1):
                raise ValueError("clock_hz must be an exact positive integer")
        elif not isinstance(value, str) or not value.strip():
            raise ValueError(f"missing benchmark condition: {name}")
    verify_artifact(report.get("artifact"), path)
    if not exact_int(report.get("warmups")):
        raise ValueError("missing valid warmup count")
    rows = report.get("measurements")
    if not isinstance(rows, list) or not 1 <= len(rows) <= 100_000:
        raise ValueError("measurement count outside supported bounds")
    samples = {}
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("invalid measurement row")
        key = row.get("pair_id")
        if not isinstance(key, str) or not re.fullmatch(r"[A-Za-z0-9_.-]{1,128}", key) or key in samples:
            raise ValueError("missing or duplicate paired measurement ID")
        if row.get("status") not in ("passed", "failed", "timed_out"):
            raise ValueError("unsupported measurement status")
        if row["status"] == "passed":
            if not exact_int(row.get("value"), 1):
                raise ValueError("measurement must be an exact positive integer")
        elif row.get("value") is not None:
            raise ValueError("failed measurements must retain a null value")
        samples[key] = row
    return samples


def distribution(values):
    q1, _, q3 = quantiles(values, n=4, method="inclusive") if len(values) > 1 else [values[0]] * 3
    p95 = quantiles(values, n=20, method="inclusive")[-1] if len(values) > 1 else values[0]
    return {"median": median(values), "iqr": q3 - q1, "p95": p95}


def paired_interval(groups, seed):
    rng = Random(seed)
    recordings = list(groups.values())
    draws = []
    for _ in range(2000):
        selected = rng.choices(recordings, k=len(recordings))
        summarized = [value for block in selected for value in block]
        draws.append(median(summarized))
    q = quantiles(draws, n=40, method="inclusive")
    return [q[0], q[-1]]


def compare(left, left_path, right, right_path):
    a, b = validate(left, left_path), validate(right, right_path)
    differences = [name for name in MATCH if left[name] != right[name]]
    if differences:
        return {"status": "INCOMPARABLE", "different_conditions": differences}
    if a.keys() != b.keys():
        return {"status": "INCOMPARABLE", "different_conditions": ["pair_id"]}
    paired = [(key, a[key], b[key]) for key in sorted(a)]
    usable = [(key, base, candidate) for key, base, candidate in paired
              if base["status"] == candidate["status"] == "passed"]
    limitations = []
    if min(left["warmups"], right["warmups"]) < 3:
        limitations.append("fewer than three warmups")
    if len(paired) < 30:
        limitations.append("fewer than thirty paired observations")
    if len(usable) != len(paired):
        limitations.append("failed or timed-out paired observations are present")
    plan = left.get("analysis_plan")
    valid_plan = (isinstance(plan, dict) and plan == right.get("analysis_plan")
                  and isinstance(plan.get("sha256"), str) and re.fullmatch("[0-9a-f]{64}", plan["sha256"])
                  and exact_int(plan.get("seed")) and plan.get("order") in ("alternating", "randomized"))
    if not valid_plan:
        limitations.append("matched analysis plan, order and bootstrap seed are absent")
    if valid_plan:
        verify_artifact(plan, left_path)
        verify_artifact(plan, right_path)
    groups = {}
    ordered = {}
    for _, base, candidate in usable:
        recording, order = base.get("recording_id"), base.get("execution_order")
        index = base.get("execution_index")
        if (not isinstance(recording, str) or not re.fullmatch(r"[A-Za-z0-9_.-]{1,128}", recording)
                or recording != candidate.get("recording_id") or order != candidate.get("execution_order")
                or order not in ("baseline_first", "candidate_first") or not exact_int(index)
                or index in ordered or index != candidate.get("execution_index")):
            ordered.clear()
            break
        ordered[index] = order
        groups.setdefault(recording, []).append(base["value"] / candidate["value"])
    orders = [ordered[index] for index in sorted(ordered)]
    if (len(groups) < 2 or set(orders) != {"baseline_first", "candidate_first"}
            or sorted(ordered) != list(range(len(usable)))
            or (valid_plan and plan["order"] == "alternating"
                and any(first == second for first, second in zip(orders, orders[1:])))):
        limitations.append("recording groups or paired execution order cannot be verified")
    result = {"status": "LIMITED" if limitations else "PAIRED_ANALYSIS_COMPUTED",
              "boundary": left["boundary"], "metric": left["metric"], "unit": left["unit"],
              "pairs": len(paired), "matched_passes": len(usable), "limitations": limitations,
              "baseline_status_counts": dict(Counter(row["status"] for row in a.values())),
              "candidate_status_counts": dict(Counter(row["status"] for row in b.values()))}
    if usable:
        result["matched_baseline"] = distribution([base["value"] for _, base, _ in usable])
        result["matched_candidate"] = distribution([candidate["value"] for _, _, candidate in usable])
    if not limitations:
        result.update(recording_blocks=len(groups), bootstrap_draws=2000, analysis_plan_sha256=plan["sha256"],
                      median_paired_ratio=median([base["value"] / candidate["value"] for _, base, candidate in usable]),
                      paired_ratio_percentile_ci95=paired_interval(groups, plan["seed"]))
    return result
