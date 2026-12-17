"""Independent audit of two G9 gate results reported by the hardware session on 2026-12-17 (ADR 0033).

E43 average EM: tests/g9_gate_wsl.py recomputes every power-grid resistor of the so2 psm reports against limits read
from the PDK tech LEF named by the run's resolved config, with power-strap widths read from the final DEF (not from the
hardware's pdn_geometry.txt or em_screen.json); the result must equal the hardware screen and pass.
E41 identities: H1 (W26 delivery) and H2 (so2) tool image, Ciel revision, tt library, SRAM macro views and SRAM instance
counts are compared from the files themselves; H2's netlist must be the one locked by contracts/h2_identity.lock.json.
Controls: an injected over-limit via current, a changed report hash, a changed macro hash and a changed instance count
must each be rejected. Hardware repo read only through git; WSL files read only.
Usage: python -B tests/audit_g9_gate.py
"""
import copy
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
HW = "E:/Codex/Fault_V2_Diamond/fault-v"
COMMIT = "f5dcd0b"
SO2 = "/home/anton/fv2_asic/ppa/h2/p860x590k5r/signoff/so2"
ASIC = "/home/anton/fv2_asic"
W26 = Path("E:/Codex/Fault_V_W24_Transfer/work/fault-v-asic/w26/delivery/Fault-V_W26")
TECH = Path("E:/Codex/Fault_V_W24_Transfer/work/fault-v-asic/routing/technology_identity.json")
MACRO = "sky130_sram_2kbyte_1rw1r_32x512_8"
IDENTITY_MACROS = (MACRO + ".antenna.lef", MACRO + ".orphan_trim_dedup.gds", MACRO + "_TT_1p8V_25C.lib")


def sha(data):
    return hashlib.sha256(data).hexdigest()


def git(path):
    return subprocess.check_output(["git", "-C", HW, "show", f"{COMMIT}:{path}"])


def wsl_audit(*extra):
    env = dict(os.environ, MSYS_NO_PATHCONV="1")
    out = subprocess.check_output(["wsl", "-d", "Ubuntu-D", "-u", "anton", "--exec", "python3",
                                   "/mnt/e/Codex/fault-v-ecosystem/tests/g9_gate_wsl.py", SO2, ASIC, *extra],
                                  env=env, timeout=1800)
    return json.loads(out)


def require(ok, what):
    if not ok:
        raise ValueError(what)


def hardware_records():
    ev = "v2/evidence/g9/so2/"
    reports = dict(reversed(line.split()) for line in git(ev + "em/em_reports.sha256").decode().splitlines())
    identity = json.loads(git(ev + "identity_manifest.json"))
    return {"em_reports": reports, "em_screen": json.loads(git(ev + "em/em_screen.json")),
            "em_screen_sha256": sha(git(ev + "em/em_screen.json")),
            "pdn_geometry": git(ev + "em/pdn_geometry.txt").decode(),
            "pdk_identity": json.loads(git(ev + "pdk_identity.json")), "identity": identity,
            "acceptance": [line for line in git("v2/docs/acceptance/ACCEPTANCE.csv").decode().splitlines()
                           if line.startswith(("E41,", "E43,"))]}


def h1_records():
    manifest = json.loads((W26 / "manifest.json").read_text(encoding="utf-8"))
    tech = json.loads(TECH.read_text(encoding="utf-8"))
    tt = [v for k, v in tech["selected_pdk_files"].items() if k.endswith("sky130_fd_sc_hd__tt_025C_1v80.lib")]
    netlist = (W26 / "H1/netlist/fault_v_asic_top.nl.v").read_text(encoding="ascii")
    count = sum(1 for line in netlist.splitlines() if line.strip().startswith(MACRO + " "))
    return {"tool_image": manifest["tool_image"], "pdk": manifest["pdk"], "tt_lib_sha256": tt,
            "macros_sha256": {name: sha((W26 / "macros" / name).read_bytes()) for name in IDENTITY_MACROS},
            "netlist_sha256": sha(netlist.encode("ascii")), "sram_instances": count}


def check(hw, h1, h2, lock):
    """Every comparison of the audit; raises ValueError on the first disagreement."""
    # E43: raw reports are the ones the hardware hashed, and the recomputed screen equals the hardware screen.
    for name in ("em-VPWR.rpt", "em-VGND.rpt"):
        require(h2["em_files_sha256"][name] == hw["em_reports"][name], f"E43 report hash {name}")
    require(h2["em_files_sha256"]["em_screen.json"] == hw["em_screen_sha256"], "E43 screen copy")
    pdk_files = hw["pdk_identity"]["files_sha256"]
    tlef_key = h2["tlef"].replace(ASIC, "/work", 1)
    require(pdk_files.get(tlef_key) == h2["tlef_sha256"], "E43 tech LEF not the recorded PDK file")
    require(h2["limits"] == hw["em_screen"]["limits"], "E43 limits differ from the tech LEF")
    geometry = {f"{n}/{l}": float(w) for n, l, w in
                (line.replace("MINW ('", "").replace("', '", " ").replace("')", "").split()
                 for line in hw["pdn_geometry"].splitlines() if line.startswith("MINW"))}
    require(h2["strap_min_width_um"] == geometry == hw["em_screen"]["min_width_um"], "E43 strap widths differ from DEF")
    for net in ("VPWR", "VGND"):
        mine = h2["em"][net]["worst"]
        theirs = {k.split(" ")[0]: v for k, v in hw["em_screen"]["nets"][net].items()}
        require(set(mine) == set(theirs), f"E43 {net} categories")
        for key, value in mine.items():
            require(abs(value["ratio"] - theirs[key]["ratio"]) <= 1e-9, f"E43 {net} {key} ratio")
    require(h2["em_pass"] and h2["worst_ratio"] <= 1.0, "E43 EM over limit")
    # E41: same tool image, PDK revision, tt library, SRAM macro views and memory capacity.
    ident = hw["identity"]
    require(h1["tool_image"] == ident["image"], "E41 tool image")
    revision = hw["pdk_identity"]["ciel_revision"]
    require(revision in h1["pdk"] and revision in h2["pdk_root"] and h2["resolved_json_sha256"] ==
            hw["pdk_identity"]["resolved_json_sha256"], "E41 PDK revision")
    tt = [v for k, v in pdk_files.items() if k.endswith("sky130_fd_sc_hd__tt_025C_1v80.lib")]
    require(h1["tt_lib_sha256"] == tt and len(tt) == 1, "E41 tt library")
    for name in IDENTITY_MACROS:
        require(h1["macros_sha256"][name] == ident["files"]["/work/macros/" + name] == h2["macros_sha256"].get(name),
                f"E41 macro {name}")
    require(h1["sram_instances"] == h2["h2_sram_instances"] == ident["macros"][MACRO] == 18, "E41 SRAM capacity")
    require(h2["netlist_sha256"] == lock["artifacts_sha256"]["runs/so2/final/nl/fault_v_asic_top.nl.v"],
            "E41 H2 netlist not the locked identity")


def main():
    run = datetime.now(timezone.utc).strftime("k8-g9-gate-audit-%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    out = ROOT / "evidence" / run
    out.mkdir()
    report = {"run_id": run, "exit": 1, "upstream_commit": subprocess.check_output(
                  ["git", "-C", HW, "rev-parse", COMMIT]).decode().strip(),
              "evidence_level": "ROUTED", "scope": "G9 E41 identities and E43 average EM, recomputed",
              "software_sha256": {p: sha((ROOT / p).read_bytes()) for p in
                                  ("tests/audit_g9_gate.py", "tests/g9_gate_wsl.py")}}
    try:
        lock = json.loads((ROOT / "contracts/h2_identity.lock.json").read_bytes())
        hw, h1, h2 = hardware_records(), h1_records(), wsl_audit()
        check(hw, h1, h2, lock)
        controls = {}
        injected = wsl_audit("--inject-current", "0.30")       # 0.30 mA through one via; limit 0.29 mA
        controls["over-limit via current"] = not injected["em_pass"] and injected["worst_ratio"] > 1.0
        for label, mutate in (
                ("changed EM report hash", lambda a, b, c: a["em_reports"].__setitem__("em-VPWR.rpt", "0" * 64)),
                ("changed macro hash", lambda a, b, c: b["macros_sha256"].__setitem__(IDENTITY_MACROS[2], "0" * 64)),
                ("changed SRAM count", lambda a, b, c: c.__setitem__("h2_sram_instances", 17)),
                ("changed strap width", lambda a, b, c: c["strap_min_width_um"].__setitem__("VPWR/met2", 0.5))):
            a, b, c = copy.deepcopy(hw), copy.deepcopy(h1), copy.deepcopy(h2)
            mutate(a, b, c)
            try:
                check(a, b, c, lock)
                controls[label] = False
            except ValueError:
                controls[label] = True
        report.update(e43={"worst_ratio": h2["worst_ratio"], "limits_from": h2["tlef"], "tlef_sha256": h2["tlef_sha256"],
                           "def_sha256": h2["def_sha256"], "strap_min_width_um": h2["strap_min_width_um"],
                           "resistors": {n: h2["em"][n]["resistors"] for n in h2["em"]},
                           "worst": {n: h2["em"][n]["worst"] for n in h2["em"]}},
                      e41={"tool_image": h1["tool_image"], "ciel_revision": hw["pdk_identity"]["ciel_revision"],
                           "tt_lib_sha256": h1["tt_lib_sha256"][0], "macros_sha256": h1["macros_sha256"],
                           "sram_instances": {"H1": h1["sram_instances"], "H2": h2["h2_sram_instances"]},
                           "h1_netlist_sha256": h1["netlist_sha256"], "h2_netlist_sha256": h2["netlist_sha256"]},
                      em_files_sha256=h2["em_files_sha256"], controls=controls,
                      hardware_acceptance_rows=hw["acceptance"])
        require(all(controls.values()), f"ineffective control: {controls}")
        report["exit"] = 0
    except (OSError, ValueError, KeyError, subprocess.SubprocessError, json.JSONDecodeError) as error:
        report["error"] = str(error)
    (out / "audit.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    report["files_sha256"] = {"audit.json": sha((out / "audit.json").read_bytes())}
    (out / "receipt.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(run, report["exit"], report.get("error", ""))
    return report["exit"]


if __name__ == "__main__":
    sys.exit(main())
