"""Recompute G9 so2 from pinned Git bytes and the matching Ubuntu-D report archive."""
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
PIN = "f319ccc"
BASE = "f7272017389aeddd950f2be43f3a36c1217891fd"
SO = "v2/evidence/g9/so2"
WSL = "/home/anton/fv2_asic/ppa/h2/p860x590k5r/signoff/so2"
MACRO = "sky130_sram_2kbyte_1rw1r_32x512_8"
CORNERS = ("max", "min", "nom")
# First observed in the WSL archive. These supplemental reports are outside the Git manifest.
REPORT_SHA = {
    ("max", "min"): "c1120d40ff16f4e0e5af8e69d73a1e1ab6084023e3413d8db3cd1ff6088832c5",
    ("max", "max"): "9998c53268bc61417dfd7ae6ecd3adc8341bddbe653132a5534e5fc176180bfd",
    ("min", "min"): "ff4886ff673021690244e790266053b93b177b4a9010c05cc3dc5889369d69a3",
    ("min", "max"): "98b2b160fc7bfa4074235f8c65a3b0133dc4d8e5ef64a7e2bc2b10a4fcaadda7",
    ("nom", "min"): "5f5e585823276c60d54acbaccc3d8e7bd730e83195ae4d5918886fe4c9351f56",
    ("nom", "max"): "a798b4fc14dfe4d27cc3348696d698954d10a7200205c7ace1e6ebe9fe8996b4",
}
META_SHA = "bd574ff5919ab4fb880d4b27c2daa26a53c4a60121cd948bfad3f1be68d20efc"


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
    require(show(PIN, "v2/" + manifest) == local and json.loads(local)["hardware_commit"] == BASE,
            "target manifest")
    before, after = snapshot(BASE), snapshot(PIN)
    changed = sorted(p for p in before.keys() | after.keys() if before.get(p) != after.get(p))
    tool = "v2/tools/fv2c.py"
    require(changed == [tool], f"source delta {changed}")
    require(before[tool] == "2d7a1cef1a2cb78a3738ea87d474c69f1a118a5ddc5da4dfa95e55804c2e19b9"
            and after[tool] == digest(show("5b96f22", tool)) ==
            "19ca3118b423e0c3524438e6997e1addeb9a934fd3d950812ef40f9d6e4ffe97", "compiler guards")
    delta = difflib.unified_diff(*(show(c, tool).decode().splitlines(True) for c in (BASE, PIN)),
                                 fromfile=BASE, tofile=PIN)
    return {"manifest_sha256": digest(local), "baseline": BASE, "baseline_sha256": before, "changed": changed,
            "compiler_sha256": after[tool], "guards_diff": "".join(delta)}


def inputs():
    files = {p[len(SO)+1:]: show(PIN, p) for p in leaves(PIN, SO)}
    require(digest(files["meta.json"]) == META_SHA, "manifest pin")
    verify_files(files)
    return files


def verify_files(files):
    meta = json.loads(files["meta.json"])
    require(set(files) == set(meta["files"]) | {"meta.json"}, "inventory")
    for name, expected in meta["files"].items():
        require(digest(files[name]) == expected, "hash " + name)
    return meta


def clock(sdc):
    periods = re.findall(r"^create_clock -name core_clk -period ([\d.]+) \[get_ports clk\]$", sdc, re.M)
    require(len(periods) == 1 and float(periods[0]) == 40, "clock period")
    return float(periods[0])


def paths(report, kind, period):
    """Check rounded arrival/required arithmetic, retain the higher precision printed slack."""
    values, violations = [], set()
    for block in report.split("Startpoint:")[1:]:
        endpoint, = re.findall(r"^Endpoint: (\S+)", block, re.M)
        require(re.findall(r"^Path Type: (\w+)", block, re.M) == [kind], "path type")
        edges = re.findall(r"([\d.-]+) +clock core_clk \((\w+) edge\)", block)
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
    require(data["die_um"] == [2644, 3607] and data["window_um"] == 700 and data["step_um"] == 70
            and data["windows_per_layer"] == 1247, "die/grid")
    grid = {(70*x, 70*y) for x in range(29) for y in range(43)}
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
    require(actual == expected and len(actual) == 11, "WSL hashes")
    require(actual[str(PurePosixPath(root).parent.parent / "inputs/k5r_so2_frozen.odb")] ==
            json.loads(files["meta.json"])["input_odb_sha256"], "input ODB")
    rdb = ET.fromstring(wsl("cat", root + "/fill/reports/fill_beol.rdb"))
    require(len(rdb.find("items")) == 0 and len(rdb.findall(".//category")) == 155, "BEOL RDB")
    layout = wsl("grep", "-E", "^UNITS DISTANCE|^DIEAREA| sky130_sram_",
                 root + "/runs/so2/final/def/fault_v_asic_top.def").decode()
    require("UNITS DISTANCE MICRONS 1000 ;" in layout and
            "DIEAREA ( 0 0 ) ( 2644000 3607000 ) ;" in layout and
            layout.count(" " + MACRO + " ") == 18, "DEF")
    return dict(sha256=actual, beol_items=0, beol_categories=155, def_extract=layout)


def timing(files, root):
    metrics = json.loads(files["metrics/so2_sta.json"])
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
        folder = f"{root}/runs/so2_sta/1-openroad-staprepnr/{corner}/"
        require(wsl("cat", folder + "checks.rpt") == raw, "WSL corner binding")
        for kind, label in (("max", "setup"), ("min", "hold")):
            name = folder + kind + ".rpt"
            data = wsl("cat", name)
            hashes[name] = digest(data)
            require(hashes[name] == REPORT_SHA[rc, kind], "WSL report hash")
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
    for label, digits, claim in (("setup", 2, 8.40), ("hold", 3, .137)):
        worst[label] = min(row[label]["ws_ns"] for row in results.values())
        require(round(worst[label], digits) == claim and
                abs(metrics[f"timing__{label}__ws"] - worst[label]) <= 1e-6, label + " claim")
    return dict(period_ns=period, MHz=1000/period, corners=results, worst_ns=worst, wsl_sha256=hashes)


def physical(files):
    post = json.loads(files["metrics/so2.json"])
    counts = {k: post[k] for k in ("klayout__drc_error__count", "antenna__violating__nets",
                                   "antenna__violating__pins", "route__antenna_violation__count")}
    require(all(v == 0 for v in counts.values()), "DRC/antenna")
    require(post["design__instance__count__macros"] == post["design__instance__count__class:macro"] == 18
            and round(2644*3607, -1) == post["design__die__area"], "geometry")
    ir = json.loads(files["metrics/so2_ir.json"])
    drops = {net: ir[f"design_powergrid__drop__worst__net:{net}__corner:nom_tt_025C_1v80"]
             for net in ("VPWR", "VGND")}
    require(max(drops.values()) == ir["design_powergrid__drop__worst"] and
            round(max(drops.values())*1000, 3) == ir["ir__drop__worst"]*1000 == .585, "IR")
    require(files["fill/fill_chain.log"].strip().endswith(b"FILL_END gen=0 chk=0 beol=0 reports=0 rc=0"),
            "fill chain")
    require(files["so2_chain.log"].strip().endswith(
        b"SIGNOFF_END post=0 sdc=0 sta_prep=0 sta=0 ir=0 view=0 lvs_prep=0 lvs=0 lvs_bad=0 fill=0"), "chain")
    return dict(tool_reported=counts, tool_reported_drop_V=drops, die_um=[2644, 3607],
                core_um2=post["design__core__area"], macros={MACRO: 18}, beol_rc=0,
                lvs=lvs(json.loads(files["metrics/so2_lvs.json"]), 0),
                negative=lvs(json.loads(files["metrics/so2_lvs_bad.json"]), 43),
                density=density(json.loads(files["fill/sliding_density.json"])))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--wsl-root", default=WSL)
    root = parser.parse_args().wsl_root
    run = datetime.now(timezone.utc).strftime("k8-g9-signoff-audit-%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    out = ROOT / "evidence" / run
    out.mkdir()
    receipt = dict(run_id=run, exit=1, upstream_commit=PIN, evidence_level="ROUTED",
                   scope="Independent record review of H2 so2 TT only. No silicon or tool rerun.",
                   software_sha256={p.name: digest(p.read_bytes()) for p in
                                    (Path(__file__), Path(__file__).with_name("mutate_g9_signoff.py"))})
    try:
        from mutate_g9_signoff import controls
        import sys
        files = inputs()
        meta = receipt["meta"] = verify_files(files)
        receipt["meta_sha256"] = META_SHA
        require(root == meta["wsl_root"].replace("~", "/home/anton"), "archive root")
        receipt["reported_verdict"] = json.loads(files["verdict.json"])["verdict"]
        receipt["documents"] = {p: digest(show(PIN, p)) for p in
                                ("v2/G09_REPORT.md", "v2/docs/research/ADR/ADR-0031-g9-h2-signoff-flow.md")}
        receipt["physical"] = physical(files)
        receipt["controls"] = controls(sys.modules[__name__], files)
        receipt["sources"] = compare_sources()
        receipt["archive"] = large(files, root)
        receipt["timing"] = timing(files, root)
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
