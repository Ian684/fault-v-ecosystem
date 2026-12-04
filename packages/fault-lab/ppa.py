"""Cross-check archived v1 H0/H1 PPA tables from pinned source reports."""
from hashlib import sha256
import json
from math import isclose, isfinite
import re
import subprocess

COMMIT = "78ac5dafed39086dcfbdd36641ed08dff7d4b1d8"
FILES = ("H0_H1_comparison.json", "H0/flow_metrics.json", "H1/flow_metrics.json",
         "H0/final_post_verified.json", "H1/H1_PPA_result.json", "H0/constraints_reviewed.sdc",
         "H1/constraints_reviewed.sdc", "H0/W25_closure_result.json", "H0/final_core_verified.json",
         "H1/H1_closure_result.json", "H1/h1_filled_independent_drc.json", "H0/H0_PPA_Report.md")
CORNERS = {f"{rc}_tt_025C_1v80" for rc in ("min", "nom", "max")}
WORKLOADS = {"idle", "mixed", "dot64_rv32i", "dot64_custom"}


def digest(raw):
    return sha256(raw).hexdigest()


def read_reports(repo):
    return {name: subprocess.check_output(
        ["git", "-C", str(repo), "show", f"{COMMIT}:final/results/{name}"], timeout=30
    ) for name in FILES}


def number(value):
    if type(value) not in (int, float) or not isfinite(value):
        raise ValueError("PPA metric must be finite")
    return value


def physical_reports(blobs, post, ppa):
    w25, core, closure, drc = (json.loads(blobs[name]) for name in FILES[7:11])
    if any(w25["gate_report_sha256"][name] != digest(blobs[f"H0/{name}.json"])
           for name in ("final_post_verified", "final_core_verified")):
        raise ValueError("H0 closure report identity mismatch")
    for key in ("filled_ODB_sha256", "fresh_netlist_sha256"):
        if w25[key] != post[key] or post[key] != core[key]:
            raise ValueError(f"H0 physical identity mismatch: {key}")
    if (closure["filled_ODB_sha256"] != ppa["candidate"]["filled_ODB_sha256"]
            or closure["dummy_filled_GDS_sha256"] != ppa["W25_method_closure"]["dummy_filled_GDS_sha256"]
            or closure["report_sha256"]["h1_filled_independent.json"] != digest(blobs[FILES[10]])):
        raise ValueError("H1 closure report identity mismatch")
    if (drc["raw_marker_count"] != drc["confirmed_partition_artifacts"] + drc["unresolved_count"]
            or drc["raw_marker_count"] != closure["numbers"]["native_DRC_raw_markers"]
            or drc["confirmed_partition_artifacts"] != closure["numbers"]["native_DRC_partition_artifacts"]
            or drc["unresolved_count"] != len(drc["unresolved"])):
        raise ValueError("H1 partition-aware DRC totals disagree")
    checks = ppa["checks"]
    counts = {"H0_open_core_DRC": post["open_core_DRC"], "H0_core_LVS_errors": core["core_LVS_errors"],
              "H0_top_level_antenna_nets": post["top_level_antenna_nets"],
              "H1_router_DRC": checks["native_router"]["DRC"],
              "H1_filled_DRC_unresolved": drc["unresolved_count"],
              "H1_core_LVS_errors": checks["core_lvs"]["design__lvs_error__count"],
              "H1_top_level_antenna_nets": checks["antenna_violating_nets"]}
    if any(type(value) is not int or value != 0 for value in counts.values()):
        raise ValueError("archived physical screens report nonzero or invalid counts")
    return counts


def power_reports(h0_report, ppa, clock):
    pattern = r"(?m)^\| (\w+) \| ([0-9,]+) \| ([0-9.]+) \| ([0-9.]+) \| ([0-9.]+) \| ([0-9.]+) \| \*\*([0-9.]+) mW\*\* \|"
    h0 = re.findall(pattern, h0_report.decode("utf-8"))
    if len(h0) != len(WORKLOADS) or {row[0] for row in h0} != WORKLOADS or set(ppa) != WORKLOADS:
        raise ValueError("missing H0/H1 power workload")
    power = {}
    for name, cycles, seq, comb, clk, sram, total in h0:
        cycles = int(cycles.replace(",", ""))
        sequential, combinational, clock_power, sram_power, h0_total = map(float, (seq, comb, clk, sram, total))
        h1 = ppa[name]
        parts = h1["group_total_mW"]
        subtotal = sum(number(parts[key]) for key in ("Sequential", "Combinational", "Clock", "Macro", "Pad"))
        h1_total = number(h1["total_mW"])
        if (cycles != h1["cycles"] or not isclose(cycles / clock, number(h1["window_us"]), abs_tol=1e-9)
                or not isclose(sequential + combinational + clock_power + sram_power, h0_total, abs_tol=0.005)
                or not isclose(subtotal, h1_total, abs_tol=0.005)
                or not all(isclose(value, h1_total, abs_tol=0.0001) for value in
                           (number(parts["Total"]), sum(map(number, h1["internal_switching_leakage_mW"]))))
                or not isclose(h1_total * h1["window_us"], number(h1["energy_nJ"]), abs_tol=1e-8)):
            raise ValueError(f"archived power arithmetic or scope mismatch: {name}")
        power[name] = {"cycles": cycles, "H0_mW": h0_total, "H1_mW": h1_total,
                       "H0_group_residual_mW": h0_total - sequential - combinational - clock_power - sram_power,
                       "H1_group_residual_mW": h1_total - subtotal}
    return power


def verify(blobs):
    table, h0, h1, post, ppa = (json.loads(blobs[name]) for name in FILES[:5])
    sdc0, sdc1 = (blobs[name] for name in FILES[5:7])
    if sdc0 != sdc1 or ppa["candidate"]["SDC_sha256"] != digest(sdc0):
        raise ValueError("H0/H1 constraints differ from their declared identity")
    clocks = re.findall(rb"(?m)^create_clock[^\r\n]* -period ([0-9.]+)", sdc0)
    if len(clocks) != 1 or not float(clocks[0]) > 0:
        raise ValueError("missing or invalid PPA clock period")
    period = float(clocks[0])
    clock = 1000 / period
    if ppa["conditions"] != {"PVT": "TT 25C 1.8V", "RC_power": "nom", "clock_MHz": clock}:
        raise ValueError("unexpected H1 clock, PVT or RC power assumption")
    physical = physical_reports(blobs, post, ppa)
    power = power_reports(blobs[FILES[11]], ppa["power"], clock)
    left = post["timing_slacks_ns"]
    setup, hold = ppa["timing"]["setup_ws_ns"], ppa["timing"]["hold_ws_ns"]
    if any(set(item) != CORNERS for item in (left, setup, hold)):
        raise ValueError("missing or unexpected TT RC timing corner")
    if tuple(raw["design__instance__count__macros"] for raw in (h0, h1)) != (18, 18):
        raise ValueError("unexpected SRAM macro count")
    area_keys = {"die__area", "core__area"} | {key.removeprefix("design__") for key in h0
                                             if key.startswith("design__instance__area")}
    count_keys = {"design__instance__count"} | {key.removeprefix("design__instance__count__") for key in h0
                                              if key.startswith("design__instance__count__")}
    expected = {"area_um2": area_keys, "instance_counts": count_keys,
                "utilization": {"all_instances", "stdcell"}, "setup_ws_ns": CORNERS,
                "hold_ws_ns": CORNERS, "fmax_MHz": CORNERS}

    rows = {}
    for group, keys in expected.items():
        if set(table[group]) != keys:
            raise ValueError(f"incomplete or unexpected PPA comparison fields: {group}")
        for key, row in table[group].items():
            if group in ("area_um2", "instance_counts", "utilization"):
                if group == "area_um2":
                    metric = "design__" + key
                elif group == "instance_counts":
                    metric = key if key == "design__instance__count" else "design__instance__count__" + key
                else:
                    metric = {"all_instances": "design__instance__utilization",
                              "stdcell": "design__instance__utilization__stdcell"}[key]
                first, second = number(h0[metric]), number(h1[metric])
            else:
                first = number(left[key]["hold" if group == "hold_ws_ns" else "setup"])
                second = number((hold if group == "hold_ws_ns" else setup)[key])
                if group == "fmax_MHz":
                    if max(first, second) >= period:
                        raise ValueError("nonpositive slack-based minimum period")
                    first, second = 1000 / (period - first), 1000 / (period - second)
            delta = second - first
            values = {"H0": first, "H1": second, "delta": delta, "delta_pct": 100 * delta / first if first else None}
            for field, value in values.items():
                actual = row[field]
                if value is None and actual is None:
                    continue
                if value is None or not isclose(number(actual), value, rel_tol=1e-9, abs_tol=1e-9):
                    raise ValueError(f"PPA mismatch: {group}/{key}/{field}")
            rows.setdefault(group, {})[key] = values
    return {"hardware_commit": COMMIT, "evidence_level": "HISTORICAL_REPORT",
            "clock_MHz": clock, "timing_conditions": "TT 25 C 1.8 V, min/nom/max RC", "sram_macros": 18,
            "verified_fields": 4 * sum(len(group) for group in rows.values()), "metrics": rows,
            "power_scope": "Archived nominal RC estimates with fixed per-bank SRAM activity model",
            "power_estimate_mW": power, "archived_open_core_checks": physical,
            "physical_scope": "Archived core and SRAM interface screens; no SRAM interior or foundry signoff",
            "fmax_scope": "Period inferred from archived setup slack",
            "source_sha256": {name: digest(raw) for name, raw in blobs.items()}}
