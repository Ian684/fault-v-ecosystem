"""Check benchmark identity, timing boundaries and matched-run readiness."""
from hashlib import sha256
import re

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
    evidence = report.get("artifact")
    if (not isinstance(evidence, dict) or not isinstance(evidence.get("path"), str)
            or not isinstance(evidence.get("sha256"), str)):
        raise ValueError("missing benchmark artifact")
    parent = path.resolve().parent
    artifact = (parent / evidence["path"]).resolve()
    if not artifact.is_relative_to(parent) or not artifact.is_file():
        raise ValueError("benchmark artifact must exist inside the manifest directory")
    h = sha256()
    with artifact.open("rb") as stream:
        while chunk := stream.read(1 << 20):
            h.update(chunk)
    if h.hexdigest() != evidence["sha256"]:
        raise ValueError("benchmark artifact hash mismatch")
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


def compare(left, left_path, right, right_path):
    a, b = validate(left, left_path), validate(right, right_path)
    differences = [name for name in MATCH if left[name] != right[name]]
    if differences:
        return {"status": "INCOMPARABLE", "different_conditions": differences}
    if a.keys() != b.keys():
        return {"status": "INCOMPARABLE", "different_conditions": ["pair_id"]}
    pairs = len(a)
    matched_passes = sum(a[key]["status"] == b[key]["status"] == "passed" for key in a)
    limitations = []
    if min(left["warmups"], right["warmups"]) < 3:
        limitations.append("fewer than three warmups")
    if pairs < 30:
        limitations.append("fewer than thirty paired observations")
    if matched_passes != pairs:
        limitations.append("failed or timed-out paired observations are present")
    return {"status": "LIMITED" if limitations else "READY_FOR_PAIRED_ANALYSIS",
            "boundary": left["boundary"], "metric": left["metric"], "unit": left["unit"],
            "pairs": pairs, "matched_passes": matched_passes, "limitations": limitations}
