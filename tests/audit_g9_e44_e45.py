"""Independent audit of G9 rows E44 and E45 as signed off by the hardware session on 2026-12-17 (ADR 0035).

E44 (floorplan trials): every trial's global-route overflow is read from the raw OpenROAD log (H1: the W26-era W24 tree,
whose sha256 must equal the hardware record; H2: the WSL ppa tree), not from the hardware summaries. The chosen trial
must be the smallest die with zero overflow, H1 and H2 configs may differ only in geometry, macro locations and paths,
utilizations must match the metrics, and placement must report no violations.
E45 (workload power): the OpenSTA group rows are re-summed; per-SRAM power is recomputed from the SRAM liberty itself
(clk0 + clk1, rise + fall internal energy at 25 MHz, plus cell leakage); SAIF hashes and windows are read from the SAIF
files; energy per hop is power x window; the GLS output words must equal the RTL words on the locked netlist; the
EM/IR rerun with the workload activity is recomputed by tests/g9_gate_wsl.py from the raw psm reports in so2/em_saif.
Controls: a changed overflow, a summed total that disagrees, a changed SRAM energy, a changed SAIF hash, a GLS word
mismatch, an extra config key and an injected over-limit via current must each be rejected.
Hardware repo read only through git; WSL and W24 files read only.
Usage: python -B tests/audit_g9_e44_e45.py
"""
import copy
from datetime import datetime, timezone
import gzip
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
HW = "E:/Codex/Fault_V2_Diamond/fault-v"
COMMIT = "ce62832"
FP = "v2/evidence/g9/floorplan_trials/"
RUN = "v2/evidence/runs/e45_gls_20261217T051211Z_d26f35/"
W24 = Path("E:/Codex/Fault_V_W24_Transfer/work/fault-v-asic")
WSL = Path("//wsl.localhost/Ubuntu-D/home/anton/fv2_asic")
SO2 = "/home/anton/fv2_asic/ppa/h2/p860x590k5r/signoff/so2"
ASIC = "/home/anton/fv2_asic"
H1_TRIALS = ("gap80", "gap85x88", "gap88x92", "gap90x95")
H2_TRIALS = ("p800x540", "p820x555", "p840x570", "p860x590")
GEOMETRY_KEYS = {"CORE_AREA", "DIE_AREA", "MACROS", "IO_PIN_ORDER_CFG", "PNR_SDC_FILE", "SIGNOFF_SDC_FILE",
                 "STA_EXTRA_CORNER_TCL_FILE", "VERILOG_FILES"}
SRAM_LIB = "macros/sky130_sram_2kbyte_1rw1r_32x512_8_TT_1p8V_25C.lib"
CLOCK_MHZ = 25.0
SUM_TOLERANCE = 1e-4   # per column, as a share of total power: OpenSTA's Total row is up to ~4e-5 off the group sum
GROUPS = ("Sequential", "Combinational", "Clock", "Macro", "Pad")


def sha(data):
    return hashlib.sha256(data).hexdigest()


def git(path):
    return subprocess.check_output(["git", "-C", HW, "show", f"{COMMIT}:{path}"])


def require(ok, what):
    if not ok:
        raise ValueError(what)


def overflow(text):
    """Total overflow of the last GRT 'Total' row of an OpenROAD global-routing log."""
    rows = re.findall(r"^Total\s+\d+\s+\d+\s+[0-9.]+%\s+\d+\s*/\s*\d+\s*/\s*(\d+)\s*$", text, re.M)
    require(rows, "no GRT Total row")
    return int(rows[-1])


def power_groups(text):
    """Group rows and the Total row (W) of an OpenSTA report_power section."""
    out = {}
    for name in GROUPS + ("Total",):
        m = re.search(rf"^{name}\s+([-0-9.e+]+)\s+([-0-9.e+]+)\s+([-0-9.e+]+)\s+([-0-9.e+]+)", text, re.M)
        require(m, f"power row {name}")
        out[name] = [float(v) for v in m.groups()]
    m = re.search(r"^unannotated\s+(\d+)", text, re.M)
    out["unannotated"] = int(m[1]) if m else None
    return out


def sram_clock_energy(lib):
    """Per-cycle internal energy (pJ) of the clk0 and clk1 pins: every when-branch must carry one value."""
    total = 0.0
    for pin in ("clk0", "clk1"):
        block = lib.split(f"pin({pin})", 1)[1].split("timing()", 1)[0]
        values = {float(v) for v in re.findall(r'values\("([-0-9.e+]+)"\)', block)}
        require(len(values) == 1, f"SRAM {pin} internal energy differs by state: {sorted(values)}")
        total += 2 * values.pop()           # rise + fall per clock cycle
    leakage = float(re.search(r"^\s*cell_leakage_power\s*:\s*([0-9.e+-]+)", lib, re.M)[1])  # not default_cell_...
    return total, leakage


def saif_header(blob):
    text = gzip.decompress(blob)[:4096].decode()
    return {"timescale": re.search(r"\(TIMESCALE\s+([^)]+)\)", text)[1].strip(),
            "duration": int(re.search(r"\(DURATION\s+(\d+)\)", text)[1])}


def wsl_em(*extra):
    env = dict(os.environ, MSYS_NO_PATHCONV="1")
    out = subprocess.check_output(["wsl", "-d", "Ubuntu-D", "-u", "anton", "--exec", "python3",
                                   "/mnt/e/Codex/fault-v-ecosystem/tests/g9_gate_wsl.py", SO2, ASIC,
                                   "--em-dir", "em_saif", *extra], env=env, timeout=1800)
    return json.loads(out)


def records():
    row = {line.split(",", 1)[0]: line for line in git("v2/docs/acceptance/ACCEPTANCE.csv").decode().splitlines()
           if line.startswith(("E44,", "E45,"))}
    trials = {}
    for name in H1_TRIALS:
        base = FP + f"h1/{name}/"
        summary = git(base + "grt_summary.txt").decode()
        src, digest = re.match(r"source: (\S+) sha256 ([0-9a-f]{64})", summary).groups()
        raw = (W24 / src).read_bytes()
        trials["H1/" + name] = {"summary": summary, "recorded_sha256": digest, "raw_sha256": sha(raw),
                                "raw_overflow": overflow(raw.decode(errors="replace")),
                                "floorplan": json.loads(git(base + "config_floorplan.json")),
                                "place": json.loads(git(base + "config_place.json")),
                                "place_metrics": json.loads(git(base + "metrics_h1_place.json")),
                                "late_metrics": json.loads(git(base + "metrics_h1_late.json"))}
    for name in H2_TRIALS:
        base = FP + f"{name}/"
        raw = (WSL / f"ppa/h2/{name}/runs/h2_grt/01-openroad-globalrouting/openroad-globalrouting.log").read_bytes()
        trials["H2/" + name] = {"summary": git(base + "grt_summary.txt").decode(), "raw_sha256": sha(raw),
                                "raw_overflow": overflow(raw.decode(errors="replace")),
                                "floorplan": json.loads(git(base + "config_floorplan.json")),
                                "place": json.loads(git(base + "config_place.json")),
                                "place_metrics": json.loads(git(base + "metrics_h2_place.json")),
                                "late_metrics": json.loads(git(base + "metrics_h2_late.json"))}
    logs = {f"{k}_{c}": git(RUN + f"power/{k}_{c}.log").decode() for k in ("active", "idle") for c in ("min", "nom", "max")}
    saif = {k: git(RUN + f"{k}.pins.saif.gz") for k in ("active", "idle")}
    lib = (WSL / SRAM_LIB).read_bytes()
    return {"rows": row, "trials": trials, "power_logs": logs, "summary": json.loads(git(RUN + "power/summary.json")),
            "meta": json.loads(git(RUN + "meta.json")), "check": json.loads(git(RUN + "check.json")),
            "import_log": git(RUN + "active.pins.import.log").decode(),
            "em_reports": dict(reversed(l.split()) for l in git(RUN + "power/em_saif/em_reports.sha256").decode().splitlines()),
            "em_screen": json.loads(git(RUN + "power/em_saif/em_screen.json")),
            "saif_sha256": {k: sha(v) for k, v in saif.items()}, "saif": {k: saif_header(v) for k, v in saif.items()},
            "sram_lib": lib.decode(), "sram_lib_sha256": sha(lib)}


def numbers(text, label):
    m = re.search(label + r"[^0-9]*([0-9.]+(?:/[0-9.]+)+)", text)
    require(m, f"claim {label!r} not found")
    return [float(v) for v in m[1].split("/")]


def check_e44(r):
    t, row = r["trials"], r["rows"]["E44"]
    h1_text, h2_text = row.split("H2, 4 trials", 1)
    claims = {"H1": numbers(h1_text, "GRT total overflow"), "H2": numbers(h2_text, "overflow")}
    util = numbers(h2_text, "utilization")
    out = {}
    for side, names in (("H1", H1_TRIALS), ("H2", H2_TRIALS)):
        dies = []
        for i, name in enumerate(names):
            x = t[f"{side}/{name}"]
            if side == "H1":
                require(x["raw_sha256"] == x["recorded_sha256"], f"E44 {side}/{name} raw log is not the recorded one")
            require(overflow(x["summary"]) == x["raw_overflow"], f"E44 {side}/{name} summary overflow != raw log")
            require(x["raw_overflow"] == claims[side][i], f"E44 {side}/{name} overflow != row claim")
            require(x["floorplan"]["DIE_AREA"] == x["place"]["DIE_AREA"], f"E44 {side}/{name} die differs by stage")
            pm = x["place_metrics"]
            require(pm["design__violations"] == 0 and pm["design__power_grid_violation__count"] == 0,
                    f"E44 {side}/{name} placement violations")
            if side == "H2":
                require(round(x["late_metrics"]["design__instance__utilization"], 2) == util[i],
                        f"E44 {name} utilization != metrics")
            _, _, w, h = x["floorplan"]["DIE_AREA"]
            dies.append((w * h, name, x["raw_overflow"]))
        zero = sorted(d for d in dies if d[2] == 0)
        require(zero, f"E44 {side} no zero-overflow trial")
        out[side] = {"chosen": zero[0][1], "overflow": [d[2] for d in dies],
                     "die_um2": {d[1]: d[0] for d in dies}}
    require(out["H1"]["chosen"] == "gap90x95" and out["H2"]["chosen"] == "p860x590", f"E44 chosen trial {out}")
    for h1, h2 in zip(H1_TRIALS, H2_TRIALS):
        for stage in ("floorplan", "place"):
            a, b = t["H1/" + h1][stage], t["H2/" + h2][stage]
            diff = {k for k in set(a) | set(b) if a.get(k) != b.get(k)}
            require(diff <= GEOMETRY_KEYS, f"E44 method differs {h1}/{h2} {stage}: {sorted(diff - GEOMETRY_KEYS)}")
            ma, mb = a["MACROS"], b["MACROS"]
            require(ma.keys() == mb.keys(), "E44 macro types differ")
            for cell in ma:
                ia, ib = ma[cell]["instances"], mb[cell]["instances"]
                require(ia.keys() == ib.keys(), f"E44 macro instances differ {h1}/{h2}")
                for inst in ia:
                    sa = {k: v for k, v in ia[inst].items() if k != "location"}
                    sb = {k: v for k, v in ib[inst].items() if k != "location"}
                    require(sa == sb, f"E44 macro {inst} differs beyond location")
                require(_names({k: v for k, v in ma[cell].items() if k != "instances"}) ==
                        _names({k: v for k, v in mb[cell].items() if k != "instances"}),
                        "E44 macro views differ beyond directory (contents: tests/audit_g9_gate.py E41)")
    return out


def check_e45(r, em, lock):
    s, logs = r["summary"], r["power_logs"]
    parsed = {k: power_groups(v) for k, v in logs.items()}
    gap = 0.0
    for key, p in parsed.items():
        cols = [sum(p[g][c] for g in GROUPS) for c in range(4)]
        for c in range(4):
            rel = abs(cols[c] - p["Total"][c]) / p["Total"][3]    # gap as a share of total power
            gap = max(gap, rel)
            require(rel <= SUM_TOLERANCE, f"E45 {key} column {c} does not sum to Total ({rel:.2e} of total power)")
        require(abs(p["Total"][3] - sum(p["Total"][:3])) / p["Total"][3] <= SUM_TOLERANCE,
                f"E45 {key} total != internal+switching+leakage")
        for g in ("Sequential", "Combinational", "Clock", "Macro"):
            require(abs(s["mW"][key][g] - p[g][3] * 1e3) <= 1e-6, f"E45 summary {key} {g} != log")
        require(abs(s["mW"][key]["Total"] - p["Total"][3] * 1e3) <= 1e-6, f"E45 summary {key} total != log")
        require(p["unannotated"] == s["mW"][key]["unannotated"], f"E45 {key} unannotated")
    # SRAM: liberty energy x clock, times 18 instances, must equal the Macro group.
    energy_pj, leak_mw = sram_clock_energy(r["sram_lib"])
    per_sram_mw = energy_pj * 1e-12 * CLOCK_MHZ * 1e6 * 1e3 + leak_mw
    count = len(re.findall(r"u_sram\s*$", logs["active_nom"].split("PW_SRAM_COUNT", 1)[1], re.M))
    require(count == 18, f"E45 SRAM rows {count}")
    for key, p in parsed.items():
        require(abs(p["Macro"][3] * 1e3 - 18 * per_sram_mw) <= 1e-4, f"E45 {key} Macro != 18 x liberty SRAM power")
    # SAIF identity and windows.
    for k in ("active", "idle"):
        require(r["saif_sha256"][k] == s["inputs"][f"{k}.pins.saif.gz"], f"E45 {k} SAIF hash")
        require(r["saif"][k]["timescale"] == "1 ps", f"E45 {k} SAIF timescale")
        require(r["saif"][k]["duration"] == round(s["windows_us"][k] * 1e6), f"E45 {k} SAIF window")
    m = re.search(r"Disconnected\s+(\d+)", r["import_log"])
    require(m and int(m[1]) == parsed["active_nom"]["unannotated"], "E45 unannotated pins are not the disconnected ones")
    hop_uj = parsed["active_nom"]["Total"][3] * s["windows_us"]["active"]
    require(abs(hop_uj * 1e3 - s["energy_per_hop_uJ_nom"] * 1e3) <= 1.0, "E45 energy per hop")
    delta = (parsed["active_nom"]["Total"][3] - parsed["idle_nom"]["Total"][3]) * 1e3
    require(abs(delta - s["workload_delta_mW_nom"]) <= 1e-3, "E45 workload delta")
    # GLS: locked netlist, 24/24 words.
    nl = [v for k, v in _walk(r["meta"]) if k.endswith("fault_v_asic_top.nl.v")]
    require(nl and set(nl) == {lock["artifacts_sha256"]["runs/so2/final/nl/fault_v_asic_top.nl.v"]},
            "E45 GLS netlist is not the locked H2 netlist")
    c = r["check"]
    require(c["passed"] and c["expected"] == c["observed"] and len(c["expected"]) == c["matching"] == 24,
            "E45 GLS words differ from RTL")
    # EM/IR rerun with the workload activity, recomputed from the raw reports.
    for name in ("em-VPWR.rpt", "em-VGND.rpt", "v-VPWR.csv", "v-VGND.csv"):
        require(em["em_files_sha256"][name] == r["em_reports"][name], f"E45 EM report hash {name}")
    require(em["em_pass"] and em["worst_ratio"] <= 1.0, "E45 EM over limit")
    for net in ("VPWR", "VGND"):
        theirs = {k.split(" ")[0]: v for k, v in r["em_screen"]["nets"][net].items()}
        for key, value in em["em"][net]["worst"].items():
            require(abs(value["ratio"] - theirs[key]["ratio"]) <= 1e-9, f"E45 EM {net} {key} ratio")
    ir = s["ir_em_with_active_saif"]
    require(abs(em["em"]["VPWR"]["ir_drop_mV"] - ir["ir_worst_mV_VPWR"]) <= 0.001 and
            abs(em["em"]["VGND"]["ir_drop_mV"] - ir["ir_worst_mV_VGND"]) <= 0.001, "E45 IR drop")
    require(abs(em["worst_ratio"] - ir["em_worst_ratio"]) <= 1e-4, "E45 EM worst ratio")
    return {"group_sum_max_relative_gap": gap, "active_nom_mW": parsed["active_nom"]["Total"][3] * 1e3, "idle_nom_mW": parsed["idle_nom"]["Total"][3] * 1e3,
            "rc_range_mW": [parsed["active_min"]["Total"][3] * 1e3, parsed["active_max"]["Total"][3] * 1e3],
            "per_sram_mW_from_liberty": per_sram_mw, "sram_clock_energy_pJ_per_cycle": energy_pj,
            "macro_share": parsed["active_nom"]["Macro"][3] / parsed["active_nom"]["Total"][3],
            "energy_per_hop_uJ": hop_uj, "workload_delta_mW": delta, "gls_words": 24,
            "ir_drop_mV": {n: em["em"][n]["ir_drop_mV"] for n in ("VPWR", "VGND")}, "em_worst_ratio": em["worst_ratio"]}


def _names(obj):
    """Macro view paths reduced to file names (the directories differ; file identity is checked by the E41 audit)."""
    if isinstance(obj, dict):
        return {k: _names(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_names(v) for v in obj]
    return obj.rsplit("/", 1)[-1] if isinstance(obj, str) else obj


def _walk(obj):
    if isinstance(obj, dict):
        for k, v in obj.items():
            if isinstance(v, str) and re.fullmatch(r"[0-9a-f]{64}", v):
                yield k, v
            else:
                yield from _walk(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from _walk(v)


def check(r, em, lock):
    return {"E44": check_e44(r), "E45": check_e45(r, em, lock)}


def main():
    run = datetime.now(timezone.utc).strftime("k8-g9-e44-e45-audit-%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    out = ROOT / "evidence" / run
    out.mkdir()
    report = {"run_id": run, "exit": 1, "upstream_commit": subprocess.check_output(
                  ["git", "-C", HW, "rev-parse", COMMIT]).decode().strip(),
              "evidence_level": "ROUTED + SIM activity", "scope": "G9 E44 floorplan trials and E45 workload power, recomputed",
              "software_sha256": {p: sha((ROOT / p).read_bytes()) for p in
                                  ("tests/audit_g9_e44_e45.py", "tests/g9_gate_wsl.py")}}
    try:
        lock = json.loads((ROOT / "contracts/h2_identity.lock.json").read_bytes())
        r, em = records(), wsl_em()
        result = check(r, em, lock)
        controls = {}
        injected = wsl_em("--inject-current", "0.30")
        controls["over-limit via current"] = not injected["em_pass"] and injected["worst_ratio"] > 1.0
        mutations = (
            ("changed H2 overflow", lambda a, e: a["trials"]["H2/p860x590"].__setitem__("raw_overflow", 3)),
            ("changed H1 raw log", lambda a, e: a["trials"]["H1/gap90x95"].__setitem__("raw_sha256", "0" * 64)),
            ("extra config key", lambda a, e: a["trials"]["H2/p860x590"]["place"].__setitem__("GRT_ADJUSTMENT", 0.1)),
            ("total disagrees with groups", lambda a, e: a["power_logs"].__setitem__(
                "active_nom", a["power_logs"]["active_nom"].replace("Total                3.596704e-02",
                                                                    "Total                3.696704e-02"))),
            ("changed SRAM energy", lambda a, e: a.__setitem__("sram_lib", a["sram_lib"].replace(
                'values("1.380840e+01")', 'values("1.280840e+01")'))),
            ("changed SAIF hash", lambda a, e: a["saif_sha256"].__setitem__("active", "0" * 64)),
            ("GLS word mismatch", lambda a, e: a["check"]["observed"].__setitem__(3, "0000007f")),
            ("changed IR drop", lambda a, e: e["em"]["VPWR"].__setitem__("ir_drop_mV", 0.7)))
        for label, mutate in mutations:
            a, e = copy.deepcopy(r), copy.deepcopy(em)
            mutate(a, e)
            try:
                check(a, e, lock)
                controls[label] = False
            except (ValueError, KeyError, IndexError, TypeError):
                controls[label] = True
        report.update(result=result, controls=controls, sram_lib_sha256=r["sram_lib_sha256"],
                      raw_grt_sha256={k: v["raw_sha256"] for k, v in r["trials"].items()},
                      em_files_sha256=em["em_files_sha256"], em_resistors={n: em["em"][n]["resistors"] for n in em["em"]},
                      hardware_acceptance_rows=list(r["rows"].values()))
        require(all(controls.values()), f"ineffective control: {controls}")
        report["exit"] = 0
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError, json.JSONDecodeError) as error:
        report["error"] = f"{type(error).__name__}: {error}"
    (out / "audit.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    report["files_sha256"] = {"audit.json": sha((out / "audit.json").read_bytes())}
    (out / "receipt.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(run, report["exit"], report.get("error", ""))
    return report["exit"]


if __name__ == "__main__":
    sys.exit(main())
