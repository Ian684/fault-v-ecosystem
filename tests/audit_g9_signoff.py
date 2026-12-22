"""Recompute a frozen H2-family sign-off (G9 so2; later H2C) from pinned Git bytes and the Ubuntu-D report archive.

Every run-specific value lives in one profile in PROFILES; the checks are shared. The default profile g9-so2 is the
audit of ADR 0031 and must reproduce its receipt. A new profile is filled only from the hardware's frozen manifest
(meta.json in Git) and its report; the numbers in "claims" are what the hardware states, and each is recomputed
here from the raw reports before it is accepted.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import difflib
from hashlib import sha256
import json
from pathlib import Path, PurePosixPath
import re
import subprocess
from uuid import uuid4
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
BASE = "f7272017389aeddd950f2be43f3a36c1217891fd"
MACRO = "sky130_sram_2kbyte_1rw1r_32x512_8"
CORNERS = ("max", "min", "nom")
# g9-so2: first observed in the WSL archive. These supplemental reports are outside the Git manifest.
G9_REPORT_SHA = {
    ("max", "min"): "c1120d40ff16f4e0e5af8e69d73a1e1ab6084023e3413d8db3cd1ff6088832c5",
    ("max", "max"): "9998c53268bc61417dfd7ae6ecd3adc8341bddbe653132a5534e5fc176180bfd",
    ("min", "min"): "ff4886ff673021690244e790266053b93b177b4a9010c05cc3dc5889369d69a3",
    ("min", "max"): "98b2b160fc7bfa4074235f8c65a3b0133dc4d8e5ef64a7e2bc2b10a4fcaadda7",
    ("nom", "min"): "5f5e585823276c60d54acbaccc3d8e7bd730e83195ae4d5918886fe4c9351f56",
    ("nom", "max"): "a798b4fc14dfe4d27cc3348696d698954d10a7200205c7ace1e6ebe9fe8996b4",
}

TO_FILL = "TO_FILL"
PROFILES = {
    "g9-so2": dict(
        pin="f319ccc", so="v2/evidence/g9/so2", tag="so2",
        wsl="/home/anton/fv2_asic/ppa/h2/p860x590k5r/signoff/so2",
        meta_sha="bd574ff5919ab4fb880d4b27c2daa26a53c4a60121cd948bfad3f1be68d20efc",
        report_sha=G9_REPORT_SHA, run_prefix="k8-g9-signoff-audit-",
        scope="Independent record review of H2 so2 TT only. No silicon or tool rerun.",
        documents=("v2/G09_REPORT.md", "v2/docs/research/ADR/ADR-0031-g9-h2-signoff-flow.md"),
        clock="core_clk", period_ns=40, die_um=[2644, 3607], macros=18, large_artifacts=11, beol_categories=155,
        lvs_bad=43, setup_ns=8.40, hold_ns=.137, ir_mV=.585,
        input_odb="inputs/k5r_so2_frozen.odb", top="fault_v_asic_top",
        sources="g9", pvt=None),
    # Caravel user area with the H2T SoC. The filled values were read on 2026-12-22 from the committed scripts and the
    # unfrozen so1 run; the audit checks every one of them again. TO_FILL values come only from the hardware's frozen
    # manifest and report. pvt is {(pvt, rc): (setup_ns, hold_ns)} as the hardware reports it.
    "h2c": dict(
        pin=TO_FILL, so=TO_FILL, tag=TO_FILL, wsl=TO_FILL, meta_sha=TO_FILL,
        report_sha={(rc, kind): TO_FILL for rc in ("max", "min", "nom") for kind in ("min", "max")},
        run_prefix="k8-h2c-signoff-audit-",
        scope="Independent record review of the H2C sign-off. No silicon or tool rerun.",
        documents=TO_FILL, clock="core_clk", period_ns=40, die_um=[2904, 3507], macros=18,
        large_artifacts=TO_FILL, beol_categories=155, lvs_bad=TO_FILL, setup_ns=TO_FILL, hold_ns=TO_FILL,
        ir_mV=TO_FILL, input_odb=TO_FILL, top="fault_v_h2c_top", sources="h2t", pvt=TO_FILL),
}
P = PROFILES["g9-so2"]


def use(name):
    global P
    profile = PROFILES[name]
    missing = sorted(k for k, v in profile.items() if v == TO_FILL or k == "report_sha" and TO_FILL in v.values())
    require(not missing, f"profile {name} waits for the hardware freeze: {', '.join(missing)}")
    P = profile
    return P


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def digest(data):
    return sha256(data).hexdigest()


def show(commit, path):
    return subprocess.check_output(["git", "-C", "E:/Codex/Fault_V2_Diamond/fault-v",
                                    "show", f"{commit}:{path}"])


def leaves(commit, directory):
    entries = show(commit, directory).decode().splitlines()
    require(entries[0].startswith("tree ") and len(entries) > 2, directory)
    for name in entries[2:]:
        path = directory + "/" + name.rstrip("/")
        if name.endswith("/"):
            yield from leaves(commit, path)
        else:
            yield path


def snapshot(commit):
    paths = ["v2/reference/oracle.py", "v2/tools/fv2c.py", "v2/spec/abi_v1.md",
             "v2/spec/cert_theorem.md", "v2/spec/numeric_contract.md", "v2/spec/theorem_R.md"]
    for folder in ("rtl", "runtime/fw2", "fpga/g8_board"):
        paths.extend(leaves(commit, "v2/" + folder))
    with ThreadPoolExecutor(4) as pool:
        return dict(zip(paths, pool.map(lambda p: digest(show(commit, p)), paths)))


def compare_sources():
    manifest = "contracts/fv2-pynq-k4_75.target.json"
    local = (ROOT / manifest).read_bytes()
    require(show(P["pin"], "v2/" + manifest) == local and json.loads(local)["hardware_commit"] == BASE,
            "target manifest")
    before, after = snapshot(BASE), snapshot(P["pin"])
    changed = sorted(p for p in before.keys() | after.keys() if before.get(p) != after.get(p))
    tool = "v2/tools/fv2c.py"
    require(changed == [tool], f"source delta {changed}")
    require(before[tool] == "2d7a1cef1a2cb78a3738ea87d474c69f1a118a5ddc5da4dfa95e55804c2e19b9"
            and after[tool] == digest(show("5b96f22", tool)) ==
            "19ca3118b423e0c3524438e6997e1addeb9a934fd3d950812ef40f9d6e4ffe97", "compiler guards")
    delta = difflib.unified_diff(*(show(c, tool).decode().splitlines(True) for c in (BASE, P["pin"])),
                                 fromfile=BASE, tofile=P["pin"])
    return {"manifest_sha256": digest(local), "baseline": BASE, "baseline_sha256": before, "changed": changed,
            "compiler_sha256": after[tool], "guards_diff": "".join(delta)}


def h2t_sources(pin=None):
    """The H2C chip must be built from the RTL that the ecosystem's H2T target pins, file by file."""
    contract = json.loads((ROOT / "contracts/fv2-pynq-h2t-k4_62.target.json").read_bytes())
    base, pin = contract["hardware_commit"], pin or P["pin"]
    names = show(pin, "v2/asic/h2c/synth/sources.txt").decode().split()
    require(len(names) == len(set(names)) and "asic/h2c/rtl/fault_v_h2c_top.sv" in names, "source list")
    with ThreadPoolExecutor(4) as pool:
        before, after = (list(pool.map(lambda n: digest(show(c, "v2/" + n)), names)) for c in (base, pin))
    changed = [n for n, a, b in zip(names, before, after) if a != b]
    require(not changed, f"H2C RTL differs from the pinned H2T target: {changed}")
    return {"target": contract["id"], "baseline": base, "sha256": dict(zip(names, after))}


def inputs():
    files = {p[len(P["so"])+1:]: show(P["pin"], p) for p in leaves(P["pin"], P["so"])}
    require(digest(files["meta.json"]) == P["meta_sha"], "manifest pin")
    verify_files(files)
    return files


def verify_files(files):
    meta = json.loads(files["meta.json"])
    require(set(files) == set(meta["files"]) | {"meta.json"}, "inventory")
    for name, expected in meta["files"].items():
        require(digest(files[name]) == expected, "hash " + name)
    return meta


def clock(sdc):
    periods = re.findall(rf"^create_clock -name {P['clock']} -period ([\d.]+) \[get_ports clk\]$", sdc, re.M)
    require(len(periods) == 1 and float(periods[0]) == P["period_ns"], "clock period")
    return float(periods[0])


def paths(report, kind, period):
    """Check rounded arrival/required arithmetic, retain the higher precision printed slack."""
    values, violations = [], set()
    for block in report.split("Startpoint:")[1:]:
        endpoint, = re.findall(r"^Endpoint: (\S+)", block, re.M)
        require(re.findall(r"^Path Type: (\w+)", block, re.M) == [kind], "path type")
        edges = re.findall(rf"([\d.-]+) +clock {P['clock']} \((\w+) edge\)", block)
        expected = (period, "rise") if kind == "max" else (0, "rise")
        require(len(edges) == 2 and (float(edges[0][0]), edges[0][1]) in
                [(0, "rise"), (period / 2, "fall")] and
                (float(edges[1][0]), edges[1][1]) == expected, "clock edge")
        arrival = float(re.search(r"([-\d.]+) +data arrival time", block)[1])
        required = float(re.search(r"([-\d.]+) +data required time", block)[1])
        (raw, status), = re.findall(r"([-\d.]+) +slack \((\w+)\)", block)
        slack = float(raw)
        computed = required - arrival if kind == "max" else arrival - required
        require(abs(computed - slack) <= 0.000005 and
                status == ("VIOLATED" if slack < 0 else "MET"), "slack arithmetic")
        values.append(slack)
        if slack < 0:
            violations.add(endpoint)
    return {"paths": len(values), "ws_ns": min(values), "violating_endpoints": len(violations)}


def checks(report, corner, period):
    require(set(re.findall(r"=+ (\S+) Corner", report)) == {corner}, "RC corner")
    setup = paths(report, "max", period)
    require(setup["paths"] == 1 and "No paths found." in report.split("report_checks --slack_max -0.01")[1],
            "setup checks")
    section = report.split("report_check_types -max_slew -max_cap -max_fanout -violators")[1]
    require(all(line.strip("= ") in ("", corner + " Corner") for line in
                section.split("report_parasitic_annotation")[0].splitlines()),
            "electrical violators")
    counts = {}
    for label in ("slew", "cap", "fanout"):
        count, = re.findall(rf"^max {label} violation count (\d+)$", report, re.M)
        counts[label] = int(count)
        require(counts[label] == 0, label)
    return setup["ws_ns"], counts


def lvs(metrics, expected):
    parts = {k: metrics["design__lvs_" + k + "__count"] for k in
             ("device_difference", "net_difference", "property_fail", "unmatched_device",
              "unmatched_net", "unmatched_pin")}
    require(all(type(v) is int and v >= 0 for v in parts.values()) and
            sum(parts.values()) == metrics["design__lvs_error__count"] == expected, "LVS total")
    return dict(parts, total=sum(parts.values()))


def density(data):
    nx, ny = (-(-(d - 700) // 70) + 1 for d in P["die_um"])  # last window may overhang the die edge
    require(data["die_um"] == P["die_um"] and data["window_um"] == 700 and data["step_um"] == 70
            and data["windows_per_layer"] == nx * ny, "die/grid")
    grid = {(70*x, 70*y) for x in range(nx) for y in range(ny)}
    require(set(data["layers"]) == set("FOM POLY LI MET1 MET2 MET3 MET4 MET5".split()), "layers")
    result = {}
    for name, layer in data["layers"].items():
        windows = layer["windows"]
        require(len(windows) == len(grid) and {(w["x_um"], w["y_um"]) for w in windows} == grid,
                "window coverage")
        lo, hi = layer["limits"]
        values = [w["density"] for w in windows]
        require(all(0 <= v <= 1 for v in values), "density range")
        failed = None
        if name != "POLY":
            failed = sum(not lo <= v <= hi for v in values)
            require(failed == layer["failed_windows"] == 0, "density failures")
        else:
            require(lo is hi is None, "POLY limits")
        require(min(values) == layer["window_min"] and max(values) == layer["window_max"], "extrema")
        result[name] = dict(windows=len(values), limits=[lo, hi], failed=failed,
                            minimum=min(values), maximum=max(values))
    return result


def wsl(*args):
    return subprocess.check_output(["wsl", "-d", "Ubuntu-D", "-u", "anton", "--exec", *args])


def large(files, root):
    expected = {}
    for line in files["large_artifacts.sha256"].decode().splitlines():
        sha, name = line.split()
        expected[str(PurePosixPath(root) / name)] = sha
    actual = {}
    for line in wsl("sha256sum", "--", *expected).decode().splitlines():
        sha, name = line.split()
        actual[name] = sha
    require(actual == expected and len(actual) == P["large_artifacts"], "WSL hashes")
    require(actual[str(PurePosixPath(root).parent.parent / P["input_odb"])] ==
            json.loads(files["meta.json"])["input_odb_sha256"], "input ODB")
    rdb = ET.fromstring(wsl("cat", root + "/fill/reports/fill_beol.rdb"))
    require(len(rdb.find("items")) == 0 and len(rdb.findall(".//category")) == P["beol_categories"], "BEOL RDB")
    layout = wsl("grep", "-E", "^UNITS DISTANCE|^DIEAREA| sky130_sram_",
                 root + f"/runs/{P['tag']}/final/def/{P['top']}.def").decode()
    x, y = (1000 * d for d in P["die_um"])
    require("UNITS DISTANCE MICRONS 1000 ;" in layout and
            f"DIEAREA ( 0 0 ) ( {x} {y} ) ;" in layout and
            layout.count(" " + MACRO + " ") == P["macros"], "DEF")
    return dict(sha256=actual, beol_items=0, beol_categories=P["beol_categories"], def_extract=layout)


def timing(files, root):
    metrics = json.loads(files[f"metrics/{P['tag']}_sta.json"])
    period = clock(files["sdc/constraints_reviewed.sdc"].decode())
    results, hashes = {}, {}
    for rc in CORNERS:
        corner = rc + "_tt_025C_1v80"
        suffix = "__corner:" + corner
        raw = files[f"metrics/sta_{rc}_checks.rpt"]
        setup, counts = checks(raw.decode(), corner, period)
        row = results[rc] = {"max_violations": counts, "git_setup_ns": setup}
        for label, count in counts.items():
            key = f"design__max_{label}_violation__count"
            require(metrics[key + suffix] == metrics[key] == count, key)
        folder = f"{root}/runs/{P['tag']}_sta/1-openroad-staprepnr/{corner}/"
        require(wsl("cat", folder + "checks.rpt") == raw, "WSL corner binding")
        for kind, label in (("max", "setup"), ("min", "hold")):
            name = folder + kind + ".rpt"
            data = wsl("cat", name)
            hashes[name] = digest(data)
            require(hashes[name] == P["report_sha"][rc, kind], "WSL report hash")
            report = data.decode()
            require(f" {corner} Corner " in report, "WSL corner")
            entry = row[label] = paths(report, kind, period)
            require(entry["paths"] == 1000 and (kind != "max" or entry["ws_ns"] == setup),
                    "path coverage or setup mismatch")
            require(abs(entry["ws_ns"] - metrics[f"timing__{label}__ws" + suffix]) <= 1e-6,
                    label + " metric")
            key = f"timing__{label}_vio__count"
            require(entry["violating_endpoints"] == metrics[key + suffix] == metrics[key] == 0, key)
    worst = {}
    for label, digits, claim in (("setup", 2, P["setup_ns"]), ("hold", 3, P["hold_ns"])):
        worst[label] = min(row[label]["ws_ns"] for row in results.values())
        require(round(worst[label], digits) == claim and
                abs(metrics[f"timing__{label}__ws"] - worst[label]) <= 1e-6, label + " claim")
    return dict(period_ns=period, MHz=1000/period, corners=results, worst_ns=worst, wsl_sha256=hashes)


def pvt(log):
    """Nine corners from pvt_sta_h2.tcl: {(pvt, rc): figures}. The SRAM macro has only a TT liberty and stays TT."""
    rows = {}
    for line in re.findall(r"^PV (.+)$", log, re.M):
        row = dict(item.split("=") for item in line.split())
        key = row.pop("pvt"), row.pop("rc")
        require(key not in rows, f"corner {key} repeated")
        rows[key] = {k: float(v) for k, v in row.items()}
    require(log.rstrip().endswith("PV_DONE") and set(rows) == {(p, r) for p in ("tt", "ss", "ff") for r in CORNERS},
            "PVT corners")
    for key, row in rows.items():
        for kind in ("setup", "hold"):
            slack, total = row[kind + "_ws"], row[kind + "_tns"]
            require((total == 0) == (slack >= 0) and total <= min(slack, 0), f"PVT {key} {kind} totals")
        row["timing_met"] = row["setup_ws"] >= 0 and row["hold_ws"] >= 0
    return rows


def ir_drop(ir):
    """Worst static drop per net in V. The claim is the worse net: VPWR in G9 so2, VGND in H2C so1."""
    drops = {net: ir[f"design_powergrid__drop__worst__net:{net}__corner:nom_tt_025C_1v80"]
             for net in ("VPWR", "VGND")}
    # ir__drop__worst is LibreLane's rounded VPWR figure, not the worst of both nets.
    require(max(drops.values()) == ir["design_powergrid__drop__worst"] and
            round(drops["VPWR"], 6) == ir["ir__drop__worst"] and
            round(max(drops.values())*1000, 3) == P["ir_mV"], "IR")
    return drops


def physical(files):
    tag = P["tag"]
    post = json.loads(files[f"metrics/{tag}.json"])
    counts = {k: post[k] for k in ("klayout__drc_error__count", "antenna__violating__nets",
                                   "antenna__violating__pins", "route__antenna_violation__count")}
    require(all(v == 0 for v in counts.values()), "DRC/antenna")
    die = P["die_um"]
    require(post["design__instance__count__macros"] == post["design__instance__count__class:macro"] == P["macros"]
            and round(die[0]*die[1], -1) == post["design__die__area"], "geometry")
    drops = ir_drop(json.loads(files[f"metrics/{tag}_ir.json"]))
    require(files["fill/fill_chain.log"].strip().endswith(b"FILL_END gen=0 chk=0 beol=0 reports=0 rc=0"),
            "fill chain")
    require(files[f"{tag}_chain.log"].strip().endswith(
        b"SIGNOFF_END post=0 sdc=0 sta_prep=0 sta=0 ir=0 view=0 lvs_prep=0 lvs=0 lvs_bad=0 fill=0"), "chain")
    return dict(tool_reported=counts, tool_reported_drop_V=drops, die_um=die,
                core_um2=post["design__core__area"], macros={MACRO: P["macros"]}, beol_rc=0,
                lvs=lvs(json.loads(files[f"metrics/{tag}_lvs.json"]), 0),
                negative=lvs(json.loads(files[f"metrics/{tag}_lvs_bad.json"]), P["lvs_bad"]),
                density=density(json.loads(files["fill/sliding_density.json"])))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--profile", default="g9-so2", choices=sorted(PROFILES))
    parser.add_argument("--wsl-root")
    args = parser.parse_args()
    use(args.profile)
    root = args.wsl_root or P["wsl"]
    run = datetime.now(timezone.utc).strftime(P["run_prefix"] + "%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    out = ROOT / "evidence" / run
    out.mkdir()
    receipt = dict(run_id=run, exit=1, upstream_commit=P["pin"], evidence_level="ROUTED", scope=P["scope"],
                   software_sha256={p.name: digest(p.read_bytes()) for p in
                                    (Path(__file__), Path(__file__).with_name("mutate_g9_signoff.py"))})
    try:
        from mutate_g9_signoff import controls
        import sys
        files = inputs()
        meta = receipt["meta"] = verify_files(files)
        receipt["meta_sha256"] = P["meta_sha"]
        require(root == meta["wsl_root"].replace("~", "/home/anton"), "archive root")
        receipt["reported_verdict"] = json.loads(files["verdict.json"])["verdict"]
        receipt["documents"] = {p: digest(show(P["pin"], p)) for p in P["documents"]}
        receipt["physical"] = physical(files)
        receipt["controls"] = controls(sys.modules[__name__], files)
        receipt["sources"] = {"g9": compare_sources, "h2t": h2t_sources}[P["sources"]]()
        receipt["archive"] = large(files, root)
        receipt["timing"] = timing(files, root)
        if P["pvt"]:
            corners = pvt(files["pvt/pvt.log"].decode())
            require({k: (v["setup_ws"], v["hold_ws"]) for k, v in corners.items()} == P["pvt"], "PVT claim")
            receipt["pvt"] = {"_".join(k): v for k, v in corners.items()}
        receipt["exit"] = 0
    except Exception as exc:
        receipt["error"] = repr(exc)
        import traceback
        traceback.print_exc()
    audit = out / "audit.json"
    audit.write_bytes((json.dumps(receipt, indent=2) + "\n").encode())
    receipt["files_sha256"] = {"audit.json": digest(audit.read_bytes())}
    (out / "receipt.json").write_bytes((json.dumps(receipt, indent=2) + "\n").encode())
    print(run, receipt["exit"])
    return receipt["exit"]


if __name__ == "__main__":
    raise SystemExit(main())
