"""Independent audit of the H2C core sign-off so3, from its receipts in the hardware repository.

Every number is recomputed from the raw reports, and the receipts are tied together by hashes:
  RTL pinned by our H2T target -> synthesized netlist -> routed netlist -> layout -> filled layout.
The outputs of the gate-level run are recomputed with our own reference. The receipts are Git objects. A few files come
from the sign-off folder in WSL: the netlist, the hashes and times of the fill files, the two DRC decks and the cell
sizes of the PDK. No tool of the chip flow runs here. CONTROLS holds changed receipts that every check must refuse.

  python -B tests/audit_h2c_signoff.py            # under a minute, writes evidence/k8-h2c-signoff-audit-*
"""
from collections import Counter
from datetime import datetime, timezone
import difflib
from functools import cache
import gzip
import io
import json
from pathlib import Path
import re
import subprocess
import sys
import tarfile
from types import SimpleNamespace
from uuid import uuid4
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / p) for p in ("tests", "packages/fault-nn", "packages/fault-cc", ".")]
import audit_g9_signoff as g9  # noqa: E402  the report readers of the G9 audit
from audit_g9_signoff import digest, require  # noqa: E402

HARDWARE = "E:/Codex/Fault_V2_Diamond/fault-v"
STREAM = Path("E:/Codex/Fault_V2_Diamond/data/derived/speech_tune_stream.npy")
PIN = "9acd9f32713d0f78acbad36c501b7dcd1b205372"
RUNS = "v2/evidence/runs/"
SIGNOFF = "p5_h2c_signoff_so3_20261222T142706Z_782b713"
META = "a97184d07d0c6028488d6370bb08de18761d384ed22f29ce54957f776ed36dc9"        # as listed in the hardware's INDEX.md
PROOFS = dict(rtl="p1_eqy_rtl_20261222T065322Z_b23ff1d", rtl_control="p1_eqy_rtl_bad_20261222T141043Z_e56f8b6",
              route="p1_eqy_route_20261222T122311Z_e7b5f99", route_control="p1_eqy_route_bad_20261222T122313Z_5e07810")
GATE, GATE_RTL = "p6_h2c_gls_gate_20261222T123247Z_85e947", "p6_h2c_gls_rtl_20261222T085652Z_0a2919"
MODEL = "v2/models/speech_pilot/kws10_c/model_flat_s1.json"
TOP, TAG, CLOCK_NS = "fault_v_h2c_top", "so3", 40
FOLDER = f"/home/anton/fv2_asic/ppa/h2c/h2c_c4j/signoff/{TAG}/"
DECKS = "/home/anton/fv2_asic/signoff_assets/sky130_fill_interaction_"
LEFS = ("/home/anton/fv2_asic/pdk/ciel/sky130/versions/8afc8346a57fe1ab7934ba5a6056ea8b43078e71/sky130A/libs.ref/sky130_fd_sc_hd/lef/"
        "sky130_fd_sc_hd.lef", f"/home/anton/fv2_asic/macros/{g9.MACRO}.lef")
# DCCURRENTDENSITY AVERAGE in the technology LEF of that PDK: mA per um of width, or per via cut.
EM_LIMITS = dict(mcon=.36, met1=2.8, via=.29, met2=2.8, via2=.48, met3=6.8, via3=.48, met4=6.8, via4=2.49, met5=10.17)
FLOPS, SRAMS = 11_334, 18
CLAIMS = dict(setup_ns=10.66, hold_ns=.196, checks=59, cones=12_565, slew_markers_ss=324, lvs_control=71)
# The interlayer deck of so3 against the one of G9 so2: LI polygons are chosen on the whole chip, then measured in tiles. No limit differs.
DECK_CHANGE = '''- $thr = "2"
+ $thr ||= "2"
+ flat
+ raise 'li with slanted edges' unless li_outside_or_touching_areaidce.non_rectilinear.is_empty?
+ tiles(70.um)
+ tile_borders(5.um)
+ li_outside_or_touching_areaidce = li_outside_or_touching_areaidce.and(li)'''.splitlines()
PROFILE = dict(clock="core_clk", period_ns=CLOCK_NS, die_um=[2904, 3507], macros=SRAMS, ir_mV=.461, pin=PIN)
# What the checks below need to know about a sign-off. tests/audit_h2c_wrapper.py has the same for the wrapper.
CORE = SimpleNamespace(
    tag=TAG, top=TOP, die_um=PROFILE["die_um"], checks=CLAIMS["checks"], not_in_metrics={"antenna_metric_keys"},
    lvs_control=CLAIMS["lvs_control"], flops=FLOPS,
    frozen=f"inputs/h2c_c4j_{TAG}_frozen.odb", clock=lambda sdc: g9.clock(sdc), drop=lambda metrics: g9.ir_drop(metrics),
    untimed=["Warning: There is 1 input port missing set_input_delay.", "reset_n"], reports={},
    nets={"VPWR", "VGND"}, em=("em", "em_saif"), fill_end="FILL_END gen=kept chk=0 beol=0 reports=0 rc=0")


# ----- reading
def show(path):
    return g9.show(PIN, path)


def committed(commit, *paths):
    """{path: bytes} of files and folders of a hardware commit, in one call."""
    data = subprocess.check_output(["git", "-c", "core.autocrlf=false", "-c", "core.eol=lf", "-C", HARDWARE, "archive", commit, "--", *paths])
    with tarfile.open(fileobj=io.BytesIO(data)) as tar:
        return {member.name: tar.extractfile(member).read() for member in tar if member.isfile()}


def receipts(commit=PIN, names=(SIGNOFF, *PROOFS.values(), GATE, GATE_RTL)):
    """{run: {file: bytes}} of all receipts."""
    runs = {name: {} for name in names}
    for path, data in committed(commit, *(RUNS + name for name in names)).items():
        run, name = path.removeprefix(RUNS).split("/", 1)
        runs[run][name] = data
    return runs


def table(data):
    head, *rows = data.decode().splitlines()
    return [dict(zip(head.split("\t"), row.split("\t"))) for row in rows]


def large(files, tag=TAG):
    """The hashes of the files that stay in WSL, by their name below the sign-off folder."""
    rows = [line.split() for line in files["large_artifacts.sha256"].decode().splitlines()]
    return {name.removeprefix(f"signoff/{tag}/").replace(f"runs/{tag}/final/", ""): sha for sha, name in rows}


def unpacked(files, name):
    """A file of a receipt, or its packed copy."""
    return files.get(name) or gzip.decompress(files.get(name + ".gz") or gzip.compress(b""))


# ----- the sign-off itself
def manifest(files):
    require(digest(files["meta.json"]) == META, "manifest pin")
    g9.verify_files(files)
    return dict(files=len(files), commit=PIN)


def verdict(files, d=CORE):
    """The hardware's verdict, check by check against the metrics and reports in Git."""
    said, runs = json.loads(files["verdict.json"]), dict(post="", sta="_sta", lvs="_lvs", lvs_bad="_lvs_bad", ir="_ir")
    names = {f"runs/{d.tag}{part}/final/metrics.json": f"metrics/{d.tag}{part}.json" for part in runs.values()} | d.reports
    for name, sha in said["file_sha256"].items():
        require(digest(unpacked(files, names.get(name, name.replace("fill/reports/", "fill/")))) == sha, f"{name} is not the file the verdict read")
    metrics = {key: json.loads(files[f"metrics/{d.tag}{part}.json"]) for key, part in runs.items()}
    compared = 0
    for name, check in said["checks"].items():
        require(check["pass"] is True, name)
        group, _, key = name.partition(":")
        if group in metrics and key not in d.not_in_metrics:
            require(metrics[group][key] == check["value"], f"{name}: the metrics say {metrics[group][key]}")
            compared += 1
    require(said["verdict"] == "PASS" and len(said["checks"]) == d.checks, "verdict")
    return dict(checks=len(said["checks"]), values_compared=compared, files_compared=len(said["file_sha256"]))


@cache
def paths(report, kind, period):
    """The controls read the same long reports again."""
    return g9.paths(report, kind, period)


def timing(files, wires=g9.CORNERS, d=CORE):
    """Setup and hold at the three wire corners: 1,000 paths each, the arithmetic of every one, and no violation."""
    metrics = json.loads(files[f"metrics/{d.tag}_sta.json"])
    period, result = d.clock(files["sdc/constraints_reviewed.sdc"].decode()), {}
    for rc in wires:
        corner = f"{rc}_tt_025C_1v80"
        setup, counts = g9.checks(files[f"sta/{rc}_checks.rpt"].decode(), corner, period)
        row = result[rc] = dict(violations=counts)
        for kind, label in (("max", "setup"), ("min", "hold")):
            report = gzip.decompress(files[f"sta/{rc}_{label}.rpt.gz"]).decode()
            require(f" {corner} Corner " in report, f"{rc} {label}: corner")
            entry = row[label] = paths(report, kind, period)
            require(entry["paths"] == 1000 and entry["violating_endpoints"] == 0, f"{rc} {label}: paths")
            require(abs(entry["ws_ns"] - metrics[f"timing__{label}__ws__corner:{corner}"]) <= 1e-6, f"{rc} {label}: metric")
        require(row["setup"]["ws_ns"] == setup, f"{rc}: two setup reports disagree")
        missing = re.search(r"\ncheck_setup .*?\n=+\n(.*)", files[f"sta/{rc}_checks.rpt"].decode(), re.S)[1].split("\n")
        require(sorted(line.strip() for line in missing if line.strip()) == sorted(d.untimed), f"{rc}: check_setup")
    worst = {label: min(row[label]["ws_ns"] for row in result.values()) for label in ("setup", "hold")}
    return dict(period_ns=period, corners=result, worst_ns=worst)


def ports(text):
    """{"input": names, "output": names} of the module header of the top. One declaration may list several names."""
    header, kind, names = re.search(rf"\bmodule {TOP}\b.*?\)\((.*?)\);", text, re.S)[1], None, dict(input=set(), output=set())
    for part in re.sub(r"//[^\n]*|\[[^\]]*\]", " ", header).split(","):
        words = part.split("=")[0].split()
        kind = words[0] if words[0] in names else kind
        names[kind].add(words[-1])
    return names


def exceptions(runs):
    """The paths that timing ignores. They may end only in the reset pins and the first synchronizer flops of the RTL."""
    sdc, rtl_name = runs[SIGNOFF]["sdc/constraints_reviewed.sdc"].decode(), {}
    for row in table(runs[PROOFS["rtl"]]["mapping.tsv"]):       # RTL flop -> cell of the synthesized netlist
        rtl_name[re.search(r"\\(\w+)\.\$auto", row["gate"])[1]] = row["name"], row["reset"]
    cell = {row["gate"]: row["gold"] for row in table(runs[PROOFS["route"]]["mapping.tsv"])}    # routed -> synthesized
    ends = sorted((rtl_name[cell[name]][0], pin) for name, pin in re.findall(r"\b(\w+)/(D|SET_B|RESET_B)\b", sdc))
    resets = {name for name, reset in rtl_name.values() if reset != "-"}
    want = [(name, "SET_B") for name in resets] + [(name, "D") for name in (
        "gpio_meta[0]", "gpio_meta[1]", "u_loader.u_rx.rx_meta", "u_soc.u_io.u_rx.rx_meta")]
    require(ends == sorted(want), f"exceptions end at {ends}")
    commands = Counter(re.findall(r"\b(set_false_path|set_multicycle_path|set_max_delay|set_min_delay|set_disable_timing|set_case_analysis|"
                                  r"set_clock_groups|set_clock_latency)\b", sdc + runs[SIGNOFF]["sdc/timing_extra.tcl"].decode()))
    require(commands == {"set_false_path": 2}, f"exceptions: {dict(commands)}")
    timed = ports(show(f"v2/asic/h2c/rtl/{TOP}.sv").decode())["input"] - {"clk", "reset_n"}
    for limit in ("max", "min"):
        found = re.findall(rf"^set_input_delay -{limit} [\d.]+ -clock core_clk \[get_ports \{{(.+?)\}}\]$", sdc, re.M)
        require({name.split("[")[0] for part in found for name in part.split()} == timed, f"input delay {limit}")
        require(re.search(rf"^set_output_delay -{limit} [\d.]+ -clock core_clk \[all_outputs\]$", sdc, re.M), f"output delay {limit}")
    return dict(ignored_ends=[f"{name}/{pin}" for name, pin in ends], timed_inputs=len(timed))


def corners(files, tt):
    """Nine corners plain and with a 5 % derate. The derate may only make a slack smaller."""
    plain = g9.pvt(files["pvt/pvt.log"].decode())
    derated = g9.pvt(files["pvt/ocv5.txt"].decode() + "PV_DONE\n")
    for key, row in plain.items():
        other = derated[key]
        require(row["timing_met"] and other["timing_met"], f"{key}: timing")
        require(all(other[k] <= row[k] for k in ("setup_ws", "hold_ws")), f"{key}: the derate helps")
        require(row["slew_vio"] == other["slew_vio"] == (CLAIMS["slew_markers_ss"] if key[0] == "ss" else 0)
                and row["cap_vio"] == other["cap_vio"] == 0, f"{key}: electrical")
        if tt and key[0] == "tt":
            require(all(abs(row[k + "_ws"] - tt[key[1]][k]["ws_ns"]) <= 6e-5 for k in ("setup", "hold")), f"{key}: not the main run")
    return {name: {"_".join(k): [v["setup_ws"], v["hold_ws"]] for k, v in rows.items()}
            for name, rows in (("plain", plain), ("derate_5_percent", derated))}


def layout(files, d=CORE):
    post, big = json.loads(files[f"metrics/{d.tag}.json"]), large(files, d.tag)
    zero = ("klayout__drc_error__count", "antenna__violating__nets", "antenna__violating__pins", "route__antenna_violation__count")
    require(all(post[k] == 0 for k in zero), "DRC or antenna")
    width, height = d.die_um
    require(post["design__instance__count__class:macro"] == SRAMS and float(f"{width * height:.6g}") == post["design__die__area"], "geometry")
    ends = re.findall(r" SIGNOFF_END (.+)", files["chain.log"].decode())
    require(ends[-1] == "post=0 sdc=0 sta_prep=0 sta=0 ir=0 view=0 lvs_prep=0 lvs=0 lvs_bad=0 fill=0", "chain")
    require(json.loads(files["meta.json"])["input_odb_sha256"] == big[d.frozen], "input ODB")
    return dict(attempts=ends, die_um=[width, height], core_um2=post["design__core__area"], standard_cell_um2=post["design__instance__area__stdcell"],
                sram_um2=post["design__instance__area__macros"], flops=post["design__instance__count__class:sequential_cell"],
                lvs=g9.lvs(json.loads(files[f"metrics/{d.tag}_lvs.json"]), 0),
                lvs_control=g9.lvs(json.loads(files[f"metrics/{d.tag}_lvs_bad.json"]), d.lvs_control),
                static_drop_V=d.drop(json.loads(files[f"metrics/{d.tag}_ir.json"])))


def fill(files, d=CORE):
    """Every repair step starts from the output of the one before, and all reports belong to the last one."""
    read = {name: json.loads(files[f"fill/{name}.json"]) for name in
            ("fom_repair", "li_repair", "density_repair", "dummy_grid", "fom_geometry", "sliding_density", "sliding_density_before")}
    big, fom, li, repair, after, before = large(files, d.tag), *(read[k] for k in (
        "fom_repair", "li_repair", "density_repair", "sliding_density", "sliding_density_before"))
    gds, final = big[f"gds/{d.top}.gds"], repair["output_fill_sha256"]
    require({fom["source_geometry_sha256"], li["source_geometry_sha256"], repair["base_sha256"], after["base_sha256"],
             before["base_sha256"], read["fom_geometry"]["source_sha256"]} == {gds}, "a fill report belongs to another layout")
    require(after["def_sha256"] == big[f"def/{d.top}.def"], "density: other DEF")
    require((li["input_fill_sha256"], repair["input_fill_sha256"], before["fill_sha256"]) ==
            (fom["output_sha256"], li["output_fill_sha256"], li["output_fill_sha256"]), "the repair steps do not follow each other")
    require({after["fill_sha256"], read["dummy_grid"]["fill_sha256"], read["fom_geometry"]["fill_sha256"]} == {final},
            "a report belongs to an earlier fill")
    require(repair["density_report_sha256"] == digest(files["fill/sliding_density_before.json"]), "density repair: other report")
    failed = {}                                             # the same check on the fill before the repair must fail
    for name, layer in before["layers"].items():
        low, high = layer["limits"]
        failed[name] = 0 if low is None else sum(not low <= w["density"] <= high for w in layer["windows"])
    require({k: v for k, v in failed.items() if v} == {k: v["windows"] for k, v in repair["layers"].items()}, "windows to repair")
    require(all(v["offgrid_markers"] == 0 for v in read["dummy_grid"]["layers"].values())
            and read["fom_geometry"]["negative_control_detected"] is True, "grid or FOM screen")
    raw = unpacked(files, "fill/fill_beol.rdb")
    report = ET.fromstring(raw)
    require(digest(raw) == big["fill/reports/fill_beol.rdb"] and report.findtext("top-cell") == d.top and
            len(report.find("items")) == 0 and len(report.findall(".//category")) == 155, "interlayer DRC")
    require(files["fill/chain.log"].decode().splitlines()[-1].endswith(d.fill_end), "fill chain")
    return dict(final_fill_sha256=final, density=g9.density(after), windows_failed_before_repair=failed)


def same_deck(decks):
    """The deck of H2C against the reviewed one of G9 so2: only the changes of DECK_CHANGE."""
    old, new = ([line.strip() for line in deck.splitlines()] for deck in decks)
    changed = [line for line in difflib.ndiff(old, new) if line[0] in "+-"]
    require(changed == DECK_CHANGE, f"the DRC deck differs: {changed}")
    return digest(decks[1].encode())


def interlayer(files, archive):
    """Did the interlayer DRC read the final fill, and does its result come from a repaired layout and not from an easier deck?"""
    big, sha, time, joined = large(files), archive["sha256"], archive["time"], archive["composite"]
    final, canonical, filled, report = (f"fill/{n}" for n in ("final_fill/fill_repaired.gds.gz", "final_fill/canonical_fill.gds.gz",
                                                              "final_fill/filled.gds.gz", "reports/fill_beol.rdb"))
    require(sha[final] == json.loads(files["fill/density_repair.json"])["output_fill_sha256"], "the final fill")
    require((sha[filled], sha[report]) == (big[filled], big[report]), "filled layout or DRC report")
    require((joined["base_sha256"], joined["fill_sha256"], joined["composite_sha256"]) == (big[f"gds/{TOP}.gds"], sha[canonical], sha[filled]),
            "the filled layout is made of other parts")
    require(time[final] < time[canonical] < time[filled] < time[report], "the DRC report is older than the filled layout")
    deck = same_deck(archive["decks"])
    earlier = ET.fromstring(archive["earlier_report"])
    require(time["deck"] < time["earlier_report"] < time[final] and len(earlier.find("items")) > 0, "no earlier failure of the same deck")
    require(re.findall(r" beol=(sky130\S+)", files["fill/chain.log"].decode())[-1] == "sky130_fill_interaction_wp.drc", "deck name")
    return dict(filled_sha256=sha[filled], deck_sha256=deck, markers_before_the_repair=len(earlier.find("items")),
                markers=0, attempts=re.findall(r" FILL_END .* rc=(\d+)", files["fill/chain.log"].decode()))


def electromigration(files, d=CORE):
    result = {}
    for run in d.em:
        screen, worst = json.loads(files[f"{run}/em_screen.json"]), (0, None)
        require(screen["limits"] == EM_LIMITS, f"{run}: not the limits of the PDK")
        for net, parts in screen["nets"].items():
            for part, row in parts.items():
                via = re.search(r"\((\w+)\)", part)
                allowed = screen["limits"][via[1]] if via else screen["limits"][part] * screen["min_width_um"][f"{net}/{part}"]
                current = float(row["resistor"].rsplit(",", 1)[1]) * 1000
                require(abs(current - row["current_mA"]) <= 1e-9 and abs(allowed - row["allowed_mA"]) <= 1e-9
                        and abs(current / allowed - row["ratio"]) <= 1e-9 and row["ratio"] < 1, f"{run} {net} {part}")
                worst = max(worst, (row["ratio"], f"{net} {part}"))
        require(set(screen["nets"]) == d.nets, f"{run}: nets")
        result[run] = dict(worst_ratio=round(worst[0], 4), at=worst[1])
    return result


def power(files, gate):
    """Tool estimates for the speech run and for idle. The groups must add up, and the SRAMs must all be there."""
    meta, result = json.loads(gate["meta.json"]), {}
    for name in ("active", "idle"):
        for rc in g9.CORNERS:
            raw = files[f"power/saif/{name}_{rc}.log"]
            require(raw == gate[f"power/{name}_{rc}.log"], "the sign-off copied another power report")
            text = raw.decode()
            groups = {m[0]: [float(v) for v in m[1:]] for m in
                      re.findall(r"^(Sequential|Combinational|Clock|Macro|Pad|Total) +(\S+) +(\S+) +(\S+) +(\S+)", text, re.M)}
            for column in range(4):                         # the tool adds up many small single-precision numbers
                require(abs(sum(v[column] for k, v in groups.items() if k != "Total") - groups["Total"][column]) <= 2e-6, "power sum")
            srams = [float(m) for m in re.findall(r"^ *\S+ +\S+ +\S+ +(\S+) u_soc\.\S+u_sram$", text, re.M)]
            require(len(srams) == SRAMS and abs(sum(srams) - groups["Macro"][3]) <= 1e-6, "SRAM power")
            result[f"{name}_{rc}_mW"] = round(1000 * groups["Total"][3], 3)
    start, end = meta["windows"]["active"]
    energy = result["active_nom_mW"] * (end - start) * CLOCK_NS / meta["windows"]["active_hops"] / 1e6
    return result | dict(derived_uJ_per_hop=round(energy, 1), note="tool estimate at TT, not measured; the SRAM model has one value for all states")


# ----- the chain from the RTL to the netlist
def pinned_rtl():
    """{file: its hashes with Unix and with Windows line ends}. The proof read a Windows checkout."""
    names = g9.h2t_sources(PIN)["sha256"]                   # refuses a file that differs from the one our H2T target pins
    blobs = {name: show("v2/" + name) for name in names}
    return {name: {digest(blob), digest(blob.replace(b"\n", b"\r\n"))} for name, blob in blobs.items()}


def proofs(runs, rtl):
    """Two proofs, RTL = synthesized netlist = routed netlist, each with a control that must fail."""
    big, inputs = large(runs[SIGNOFF]), {k: json.loads(runs[v]["inputs.json"]) for k, v in PROOFS.items()}
    for case, files in inputs.items():
        read = {name.removeprefix("/v2/"): sha for name, sha in files.items() if name.startswith("/v2/")}
        require(read.keys() == rtl.keys() and all(sha in rtl[name] for name, sha in read.items()), f"{case}: other RTL than our target pins")
    mapped = {case: files["/work/design_h2c/mapped_top_h2c_s4.v"] for case, files in inputs.items()}
    require(len(set(mapped.values())) == 1, "the two proofs use different synthesized netlists")
    require({inputs[c]["/work/ppa/h2c/h2c_c4j/eqy/so3/so3.nl.v"] for c in ("route", "route_control")} == {big[f"nl/{TOP}.nl.v"]},
            "the proven netlist is not the signed-off one")
    ends = {}
    for case in ("rtl", "route"):
        run = runs[PROOFS[case]]
        rows, pairs, counts = table(run["results.tsv"]), table(run["mapping.tsv"]), json.loads(run["counts.json"])
        require(all(r["result"] == "PROVED" for r in rows) and [int(r["id"]) for r in rows] == list(range(CLAIMS["cones"])), f"{case}: cones")
        ends[case] = {r["output"] for r in rows if r["output"].startswith("OUT ")}
        flops = [r["output"] for r in rows if r["output"].startswith("D ")]
        # Our own count: every pin into a 1rw1r SRAM (clk 2, csb 2, web, wmask 4, addr 18, din 32) and every output port.
        srams = {name for name in ends[case] if ".u_sram." in name}
        require(len(srams) == SRAMS * 59 and len(flops) == len(set(flops)) == FLOPS and len(rows) == len(flops) + len(ends[case]),
                f"{case}: comparison points")
        require(len(pairs) == FLOPS and all(len({p[side] for p in pairs}) == FLOPS for side in ("gold", "gate")), f"{case}: pairs")
        require((counts["status"], counts["unmatched_gold"], counts["unmatched_gate"]) == ("PROVED", 0, 0), f"{case}: unmatched")
    require(ends["rtl"] == ends["route"], "the two proofs compare different outputs")
    compared = {re.sub(r"\[\d+\]$", "", name[4:]) for name in ends["rtl"] if ".u_sram." not in name}
    require(compared == ports(show(f"v2/asic/h2c/rtl/{TOP}.sv").decode())["output"], "output ports")
    bad = [r for r in table(runs[PROOFS["route_control"]]["results.tsv"]) if r["result"] != "PROVED"]
    target = re.search(r"control: inverted the D pin of (\S+)", runs[PROOFS["route_control"]]["driver.log"].decode())[1]
    require([(r["output"], r["result"]) for r in bad] == [("D " + target, "FAIL")], "route control")
    control = json.loads(runs[PROOFS["rtl_control"]]["counts.json"])
    require((control["result"], control["status"]) == ("FAIL", "CONTROL_DETECTED") and "cex00000.json" in runs[PROOFS["rtl_control"]], "RTL control")
    return dict(rtl_files=len(rtl), synthesized_sha256=mapped["rtl"], routed_sha256=big[f"nl/{TOP}.nl.v"], cones=CLAIMS["cones"],
                flops=FLOPS, sram_pins=SRAMS * 59, output_bits=len(ends["rtl"]) - SRAMS * 59, controls_failed_as_expected=2)


def read_archive():
    """The files from WSL. Only small ones come over whole. The fill files are 250 MB each and are hashed there."""
    cat = lambda path: g9.wsl("cat", path).decode()
    names = [f"fill/{n}" for n in ("final_fill/fill_repaired.gds.gz", "final_fill/canonical_fill.gds.gz", "final_fill/filled.gds.gz", "reports/fill_beol.rdb")]
    earlier, = g9.wsl("find", FOLDER + "fill", "-path", "*/previous.*/fill_beol.rdb").decode().split()
    paths = {FOLDER + name: name for name in names} | {DECKS + "wp.drc": "deck", earlier: "earlier_report"}
    times = (line.split(" ", 1) for line in g9.wsl("stat", "-c", "%Y %n", *paths).decode().splitlines())
    return dict(netlist=cat(f"{FOLDER}runs/{TAG}/final/nl/{TOP}.nl.v"), lef="\n".join(map(cat, LEFS)), decks=[cat(DECKS + n) for n in ("tiled.drc", "wp.drc")],
                composite=json.loads(cat(FOLDER + "fill/final_fill/filled.gds.gz.json")), earlier_report=cat(earlier),
                time={paths[name]: int(second) for second, name in times},
                sha256={paths[line[66:]]: line[:64] for line in g9.wsl("sha256sum", *list(paths)[:4]).decode().splitlines()})


def netlist(files, archive, d=CORE):
    """Cells and areas counted in the signed-off netlist itself, and a look at every driver that has no wire data."""
    text, lef = archive["netlist"], archive["lef"]
    require(digest(text.encode()) == large(files, d.tag)[f"nl/{d.top}.nl.v"], "not the signed-off netlist")
    said = json.loads(files[f"metrics/{d.tag}.json"])
    size = {name: float(w) * float(h) for name, w, h in
            re.findall(r"^MACRO (\S+)\n(?:(?!MACRO ).*\n)*?\s*SIZE\s+(\S+)\s+BY\s+(\S+)\s*;", lef, re.M)}
    count, area, pins, uses = Counter(), Counter(), {}, Counter()
    for master, name, body in re.findall(r"^\s*(sky130_\w+)\s+(\\\S+ |\w+)\s*\((.*?)\);", text, re.M | re.S):
        kind = next((k for k, mark in dict(sram="sram", tap="__tapvpwrvgnd", diode="__diode", fill="__fill|__decap", flop="__df").items()
                     if re.search(mark, master)), "logic")
        count[kind] += 1
        area[kind] += size[master]
        for pin, value in re.findall(r"\.(\w+)\(([^()]*)\)", body):
            nets = [net.strip() for net in value.strip().strip("{}").split(",")]
            pins[name.strip().lstrip("\\"), pin] = nets
            uses.update(nets)
    standard = sum(v for k, v in area.items() if k not in ("sram", "fill"))
    for key, value in dict(design__instance__count=count.total(), design__instance__area__stdcell=standard, design__instance__area__macros=area["sram"],
                           **{"design__instance__area__class:fill_cell": area["fill"]}).items():
        require(float(f"{value:.6g}") == float(f"{said[key]:.6g}"), f"{key}: the netlist gives {value}")
    require((count["flop"], count["sram"]) == (d.flops, SRAMS), "flops or SRAMs")
    # A driver without wire data is timed as if its wire had no delay. That is only right when nothing is connected to it.
    bare = {rc: re.findall(r"^ (\S+)/(\w+)(?:\[(\d+)\])?$", re.search(
        r"\nFound \d+ unannotated drivers\.\n(.*?)Found 0 partially", files[f"sta/{rc}_checks.rpt"].decode(), re.S)[1], re.M) for rc in g9.CORNERS}
    require(bare["max"] == bare["min"] == bare["nom"], "drivers without wire data")
    top = set(re.findall(r"^\s*(?:input|output)\s+(?:\[[^\]]*\]\s*)?(\w+)", text, re.M))
    for name, pin, bit in bare["max"]:
        nets = pins.get((name.replace("\\", ""), pin), [""])
        net = nets[len(nets) - 1 - int(bit)] if bit else nets[0]
        require(net == "" or (uses[net] == 1 and net.split("[")[0].strip("\\ ") not in top), f"{name}/{pin} has a load and no wire data")
    return dict(instances=count.total(), cells=dict(count), area_um2={k: round(v, 1) for k, v in area.items()}, standard_cell_um2=round(standard, 1),
                drivers_without_wire_data=len(bare["max"]), of_these_with_a_load=0)


def gate_level(runs, stream=None, simulated=GATE):
    """Our own reference recomputes every class and logit that the signed-off netlist gave."""
    import native
    import numpy as np
    import stream_v2
    gate, rtl = runs[simulated], runs[GATE_RTL]
    meta = json.loads(gate["meta.json"])
    hashes = {re.split(r"[\\/]", name)[-1]: sha for name, sha in meta["hashes"].items()}
    require(hashes[f"{TOP}.nl.v"] == large(runs[SIGNOFF])[f"nl/{TOP}.nl.v"], "the simulated netlist is not the signed-off one")
    marks = [[line for line in run["check.log"].decode().splitlines() if re.match(r"(OUT|BOOTED|FED|DONE|QUIET) ", line)] for run in (gate, rtl)]
    require(marks[0] == marks[1], "netlist and RTL differ")
    model = json.loads(show(MODEL))
    ir, hop, words = native.parse(model, "0" * 64), 256, [int(line.split()[2], 16) for line in marks[0] if line.startswith("OUT")]
    size, stream = len(ir["fc2"]["weights"]) + 6, np.load(STREAM) if stream is None else stream
    hops = len(words) // size
    samples = np.asarray(stream[:hops * hop]).astype(np.int8)
    text = "".join(f"{word:08x}\r\n" for word in np.frombuffer(samples.tobytes(), "<u4"))    # written on Windows
    require(digest(text.encode()) == hashes["stream.hex"], "the input is not the speech tune stream")
    for number, (logits, best, *_) in enumerate(stream_v2.stream(ir, samples.tolist(), hop)):
        got = words[number * size:(number + 1) * size]
        want = [0xF3000000 | number, 0xF2000000 | number, *(v & 0xFFFFFFFF for v in logits), best, 0xF4000000 | number]
        require(got[:len(want)] == want, f"hop {number}: {got[:len(want)]} instead of {want}")
    ends = [int(line.split()[1]) for line in marks[0] if line.startswith("OUT")][size - 4::size]
    return dict(hops=hops, words_compared=hops * (size - 2), same_cycles_as_rtl=True, cycles_per_hop=[b - a for a, b in zip(ends, ends[1:])],
                input_sha256=hashes["stream.hex"], model=MODEL)


# What must be refused: check, receipts, file, old text, new text, and words of the refusal.
CONTROLS = [
    ("manifest", (SIGNOFF,), "sdc/timing_extra.tcl", "source ", "#source ", "hash sdc/timing_extra.tcl"),
    ("verdict", (SIGNOFF,), "verdict.json", '"rule": "== 0",\n      "pass": true', '"rule": "== 0",\n      "pass": false', "klayout__drc_error__count"),
    ("verdict", (SIGNOFF,), "verdict.json", '"value": 0,', '"value": 1,', "the metrics say 0"),
    ("verdict", (SIGNOFF,), f"metrics/{TAG}_lvs.json", '"design__lvs_error__count": 0', '"design__lvs_error__count": 1', "not the file the verdict read"),
    ("timing", (SIGNOFF,), "sdc/constraints_reviewed.sdc", "-period 40.0", "-period 50.0", "clock period"),
    ("timing", (SIGNOFF,), "sta/max_checks.rpt", "max slew violation count 0", "max slew violation count 2", "slew"),
    ("timing", (SIGNOFF,), "sta/max_setup.rpt.gz", " 10.663225 ", " 10.763225 ", "slack arithmetic"),
    ("exceptions", (SIGNOFF,), "sdc/constraints_reviewed.sdc", "_165423_/D", "_165424_/D", "rx_sync"),
    ("exceptions", (SIGNOFF,), "sdc/constraints_reviewed.sdc", "set_load 0.03", "set_multicycle_path 2 -to [all_outputs]\nset_load 0.03", "set_multicycle_path"),
    ("exceptions", (SIGNOFF,), "sdc/constraints_reviewed.sdc", "set_input_delay -max 4.13 -clock core_clk [get_ports {wbs_stb_i}]\n", "", "input delay max"),
    ("corners", (SIGNOFF,), "pvt/ocv5.txt", "hold_ws=0.0156", "hold_ws=0.0456", "the derate helps"),
    ("corners", (SIGNOFF,), "pvt/pvt.log", "setup_ws=1.8643 setup_tns=0.0000", "setup_ws=-0.0100 setup_tns=-0.0100", "timing"),
    ("corners", (SIGNOFF,), "pvt/pvt.log", "PV_DONE", "", "PVT corners"),
    ("layout", (SIGNOFF,), f"metrics/{TAG}.json", '"antenna__violating__nets": 0', '"antenna__violating__nets": 1', "DRC or antenna"),
    ("layout", (SIGNOFF,), f"metrics/{TAG}_lvs_bad.json", '"design__lvs_error__count": 71', '"design__lvs_error__count": 0', "LVS total"),
    ("layout", (SIGNOFF,), "chain.log", "lvs=0 lvs_bad=0 fill=0", "lvs=1 lvs_bad=0 fill=0", "chain"),
    ("fill", (SIGNOFF,), "fill/li_repair.json", '"input_fill_sha256": "b35da2', '"input_fill_sha256": "b35da3', "do not follow each other"),
    ("fill", (SIGNOFF,), "fill/dummy_grid.json", '"offgrid_markers": 0', '"offgrid_markers": 3', "grid"),
    ("fill", (SIGNOFF,), "fill/sliding_density.json", '"failed_windows": 0', '"failed_windows": 1', "density failures"),
    ("fill", (SIGNOFF,), "fill/fill_beol.rdb.gz", "<items>", "<items><item/>", "interlayer DRC"),
    ("interlayer", (SIGNOFF,), "fill/density_repair.json", '"output_fill_sha256": "fe0d6d', '"output_fill_sha256": "5e9829', "the final fill"),
    ("interlayer", (SIGNOFF,), "large_artifacts.sha256", "4a38270a", "b616cb88", "filled layout"),
    ("electromigration", (SIGNOFF,), "em_saif/em_screen.json", '"via": 0.29', '"via": 2.9', "limits of the PDK"),
    ("electromigration", (SIGNOFF,), "em/em_screen.json", '"current_mA": 0.0', '"current_mA": 0.9', "em V"),
    ("power", (SIGNOFF, GATE), "active_nom.log", "Total                4.1", "Total                3.1", "power sum"),
    ("power", (SIGNOFF,), "active_nom.log", "Total                4.1", "Total                3.1", "another power report"),
    ("equivalence", (PROOFS["route"],), "results.tsv", "\tPROVED\t", "\tTIMEOUT\t", "cones"),
    ("equivalence", (PROOFS["route"],), "mapping.tsv", "_158383_\t_158383_", "_158383_\t_158382_", "pairs"),
    ("equivalence", (PROOFS["route"],), "inputs.json", "e688ca4d", "e688ca4e", "not the signed-off one"),
    ("equivalence", (PROOFS["rtl"],), "inputs.json", "24fb0012", "24fb0013", "other RTL"),
    ("equivalence", (PROOFS["route_control"],), "results.tsv", "\tFAIL\t", "\tPROVED\t", "route control"),
    ("equivalence", (PROOFS["rtl_control"],), "counts.json", "CONTROL_DETECTED", "CONTROL_MISSED", "RTL control"),
    ("gate_level", (GATE,), "check.log", "OUT 32874 ffffff66", "OUT 32874 ffffff67", "netlist and RTL differ"),
    ("gate_level", (GATE, GATE_RTL), "check.log", "OUT 32874 ffffff66", "OUT 32874 ffffff67", "hop 0"),
    ("netlist", (SIGNOFF,), f"metrics/{TAG}.json", '"design__instance__area__stdcell": 1152450', '"design__instance__area__stdcell": 1052450', "the netlist gives"),
    ("netlist", (SIGNOFF,), "sta/*_checks.rpt", " _169034__1524/HI", " _169035_/Q", "has a load"),
]


def checks(rtl, archive):
    """{name: check of all receipts}"""
    one = lambda check, *more: lambda runs: check(runs[SIGNOFF], *more)
    return dict(manifest=one(manifest), verdict=one(verdict), timing=one(timing), exceptions=exceptions, layout=one(layout), fill=one(fill),
                corners=lambda runs: corners(runs[SIGNOFF], None), electromigration=one(electromigration),
                power=lambda runs: power(runs[SIGNOFF], runs[GATE]), equivalence=lambda runs: proofs(runs, rtl), gate_level=gate_level,
                netlist=one(netlist, archive), interlayer=one(interlayer, archive))


def refused(reason, check, *arguments):
    """The check must refuse the arguments, and for this reason."""
    try:
        check(*arguments)
    except ValueError as error:
        require(reason in str(error), f"{reason}: refused for another reason: {error}")
        return reason
    raise ValueError(f"{reason}: a changed input was accepted")


def controls(runs, checks, cases):
    """Change one receipt at a time. Every change must be refused by the check it belongs to, for the reason it was made for."""
    done = []
    for check, names, pattern, old, new, reason in cases:
        changed = dict(runs)
        for run in names:
            files = changed[run] = dict(runs[run])
            hits = [name for name in files if re.fullmatch(pattern.replace("*", r"\w+"), name)] or [n for n in files if n.endswith("/" + pattern)]
            require(hits, f"no {pattern} in {run}")
            for name in hits:
                raw = gzip.decompress(files[name]) if name.endswith(".gz") else files[name]
                require(old.encode() in raw, f"{old!r} is not in {name}")
                raw = raw.replace(old.encode(), new.encode(), 1)
                files[name] = gzip.compress(raw, 1) if name.endswith(".gz") else raw
        done.append(f"{check}: " + refused(reason, checks[check], changed))
    return done


FINDINGS = [
    "The report of the interlayer DRC does not name the layout it read, and the receipts in Git hold neither that hash chain "
    "(final fill, canonical fill, filled layout) nor the hash of the new DRC deck. We closed the gap from the sign-off folder in WSL.",
    "meta.json lists the sign-off scripts as uncommitted changes and has no hash of them. They were committed two minutes later, so "
    "Git cannot show which version ran.",
    "ir_drop_worst_v in meta.json is the drop on VPWR (0.457 mV). The worst of both nets is VGND with 0.461 mV.",
]
OPEN = [
    "The layout, DEF, parasitics and full EM reports in WSL were not read by us. No DRC, LVS or timing tool was run again.",
    "No gate-level run with delays. The gate-level run is functional, the timing is static.",
    "The SRAM macro has timing data for the typical corner only, so its slow and fast corners are not covered by the nine corners.",
    "324 slew markers on SRAM pins in the slow corner. The hardware reports them as well.",
    "The user project wrapper and the official precheck. The core is not the final freeze before they pass.",
    "No silicon.",
]


def audit(runs, rtl, archive):
    result = {name: check(runs) for name, check in checks(rtl, archive).items()}
    worst = result["timing"]["worst_ns"]
    require((round(worst["setup"], 2), round(worst["hold"], 3)) == (CLAIMS["setup_ns"], CLAIMS["hold_ns"]), "claimed slack")
    corners(runs[SIGNOFF], result["timing"]["corners"])     # the typical corners must be the main run
    return result


def main():
    g9.P = PROFILE                                          # the report readers of the G9 audit take their values from here
    folder = ROOT / "evidence" / datetime.now(timezone.utc).strftime(f"k8-h2c-signoff-audit-%Y%m%dT%H%M%SZ-{uuid4().hex[:8]}")
    folder.mkdir()
    receipt = dict(run_id=folder.name, exit=1, evidence_level="ROUTED", hardware_commit=PIN, signoff=SIGNOFF,
                   scope="Independent record review of the H2C core sign-off so3. No silicon, no tool rerun, not the final freeze.",
                   software_sha256={p.name: digest(p.read_bytes()) for p in (Path(__file__), Path(g9.__file__))})
    try:
        runs, rtl, archive = receipts(), pinned_rtl(), read_archive()
        result = audit(runs, rtl, archive) | dict(controls_refused=controls(runs, checks(rtl, archive), CONTROLS))
        (folder / "audit.json").write_text(json.dumps(result, indent=1) + "\n", encoding="utf8", newline="\n")
        receipt.update(exit=0, claims_reproduced=CLAIMS, findings=FINDINGS, open=OPEN)
        print(json.dumps({k: v for k, v in result.items() if k not in ("timing", "fill")}, indent=1))
    finally:
        receipt["files_sha256"] = {p.name: digest(p.read_bytes()) for p in folder.iterdir()}
        (folder / "receipt.json").write_text(json.dumps(receipt, indent=1) + "\n", encoding="utf8", newline="\n")
        print(folder.name, "exit", receipt["exit"])
    return receipt["exit"]


if __name__ == "__main__":
    sys.exit(main())
