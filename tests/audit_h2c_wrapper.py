"""Independent audit of the final H2C chip: the core so3 inside the Caravel wrapper ws3.

The receipts go through the checks of the core audit (tests/audit_h2c_signoff.py). The rest does not believe any report.
It reads the frozen netlists and layouts with our own readers (tests/layout_compare.py):
  drawing   the layout that DRC and LVS read (GDS) draws what was timed (DEF), element by element, and is built of PDK cells
  lvs       the netlist that Magic extracted from the GDS is the signed-off netlist
  shell     the core in the wrapper is the signed-off so3, and every output of the wrapper does what its RTL says
Changed layouts, netlists and receipts (CONTROLS) must all be refused. No tool of the chip flow runs here.

  python -B tests/audit_h2c_wrapper.py            # about a minute, writes evidence/k8-h2c-wrapper-audit-*
"""
from collections import Counter
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
import csv
from datetime import datetime, timezone
from functools import cache
import gzip
import hashlib
from itertools import product
import json
from pathlib import Path
import re
import sys
from types import SimpleNamespace
from uuid import uuid4
import xml.etree.ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parent))
import audit_h2c_signoff as core  # noqa: E402
from audit_h2c_signoff import ROOT, RUNS, digest, g9, refused, require  # noqa: E402
import layout_compare as lc  # noqa: E402

PIN = "5d0c8d7bf2beb6a2f1f802cbd0f320fd13ba7049"
SIGNOFF = "p5_h2c_signoff_ws3_20261222T222343Z_3082211"
CVC, MAGIC = "p5_h2c_precheck_cvc_20261223T001512Z_99eea7", "p5_h2c_magic_drc_20261223T003305Z_aeb65d"
FREEZE = "h2c_freeze_20261222T235526Z_437d42"
DELAYS = dict(tt_nom="p1_h2c_sdf_tt_nom_20261222T185543Z_eb4179", ff_min="p1_h2c_sdf_ff_min_20261222T185423Z_840fe5",
              ss_max="p1_h2c_sdf_ss_max_20261222T185304Z_a0b090")
TOO_FAST = {30: "p1_h2c_sdf_ss_max_control_20261222T222434Z_6f92b8", 20: "p1_h2c_sdf_ss_max_control_20261222T222334Z_39062c",
            10: "p1_h2c_sdf_ss_max_control_20261222T185853Z_4290af"}
TAG, TOP, SRAM = "ws3", "user_project_wrapper", g9.MACRO
RTL, PINMAP, WRAPPER_FILES = "v2/asic/h2c/rtl/user_project_wrapper.v", "v2/asic/h2c/pinmap.csv", "v2/asic/h2c/wrapper/"
RTL_SHA256 = "016f910cb761511d6c8a7bc7cb541ee6856929b8ce88f04fd2398a76a6a39364"     # the RTL that `shell` was written from

ARCHIVE = Path("E:/Codex/Fault_V2_Diamond/release/h2c-so3-ws3")
FINAL, CORE_NETLIST = f"wrapper_ws3/signoff/{TAG}/runs/{TAG}/final/", "core_so3/signoff/so3/runs/so3/final/nl/fault_v_h2c_top.nl.v"
NETLIST, POWERED, DEF, GDS = (f"{FINAL}{kind}/{TOP}.{end}" for kind, end in (("nl", "nl.v"), ("pnl", "pnl.v"), ("def", "def"), ("gds", "gds")))
EXTRACTED = f"wrapper_ws3/signoff/{TAG}/precheck/lvs/outputs/reports/{TOP}.gds.spice.gz"
PDK = core.LEFS[0].removesuffix("lef/sky130_fd_sc_hd.lef")
LIBERTY, CELL_GDS, SRAM_GDS = PDK + "lib/sky130_fd_sc_hd__tt_025C_1v80.lib", PDK + "gds/sky130_fd_sc_hd.gds", f"/home/anton/fv2_asic/macros/{SRAM}.gds"
CARAVEL = "/home/anton/fv2_tools/src/caravel_user_project_chipfoundry"          # the user project template of the shuttle
CARAVEL_SDC, CARAVEL_PINS = (f"{CARAVEL}/openlane/user_project_wrapper/{n}" for n in ("signoff.sdc", "fixed_dont_change/user_project_wrapper.def"))

# Pads of the RTL: what drives them. All other pads are inputs or unused.
PADS = {9: "uart_tx", 12: "gpio_out[0]", 13: "gpio_out[1]", 14: "gpio_out[2]", 15: "gpio_out[3]", 16: "running", 17: "boot_error"}
INPUT_PADS = {"io_in[8]": "uart_rx", "io_in[10]": "gpio_in[0]", "io_in[11]": "gpio_in[1]"}
RESET, ACTIVE = ("wrap_rst_inv", "Y"), ("wrap_release_3", "Q")
SYNCHRONIZERS = 4                                                               # two UART receivers (boot loader, program) and two GPIO inputs
CORE_PORTS = {"clk": ("port", "wb_clk_i"), "reset_n": RESET} | {name: ("port", pad) for pad, name in INPUT_PADS.items()}
SUPPLY = dict(VPWR="vccd1", VPB="vccd1", vccd1="vccd1", VGND="vssd1", VNB="vssd1", vssd1="vssd1")
# The one part of the SRAM that is not the OpenRAM macro: this strip on met2 (nm) is missing. It was cut out in week 25 (trim_orphan_macro.py).
TRIMMED, TRIMMED_STRIP = SRAM + "_control_logic_r", (12_770, 0, 12_910, 42_620)
NARROWEST = dict(met1=.14, met2=.14, met3=.3, met4=.3, met5=1.6)                # um, WIDTH in the technology LEF

ANALOG, IO_IN = [f"analog_io[{n}]" for n in range(29)], [f"io_in[{n}]" for n in range(38)]
WRAPPER = SimpleNamespace(
    tag=TAG, top=TOP, die_um=[2920, 3520], checks=66, lvs_control=185, flops=11_338, nets={"vccd1", "vssd1"}, em=("em",),
    not_in_metrics={"antenna_metric_keys", "netgen_final_result", "worst_drop_by_net", "total_power"},
    reports={f"runs/{TAG}_lvs{x}/2-netgen-lvs/reports/lvs.netgen.rpt": f"lvs/lvs{x}.netgen.rpt" for x in ("", "_bad")}
    | {f"runs/{TAG}_ir/1-openroad-irdropreport/irdrop.rpt": "ir/irdrop.rpt"},
    frozen=f"inputs/{TAG}_frozen.odb", fill_end="FILL_END gen=0 chk=0 beol=0 reports=0 rc=0",
    clock=lambda sdc: next(words[1] for name, words, _ in constraints(sdc) if name == "create_clock"),
    drop=lambda metrics: {net: metrics[f"design_powergrid__drop__worst__net:{net}__corner:nom_tt_025C_1v80"] for net in ("vccd1", "vssd1")},
    untimed=["Warning: There are 68 input ports missing set_input_delay.", *ANALOG, *IO_IN, "user_clock2",
             "Warning: There are 43 unconstrained endpoints.", *ANALOG, *(f"io_{kind}[{n}]" for kind in ("oeb", "out") for n in PADS)])
PROFILE = dict(clock="clk", period_ns=core.CLOCK_NS, die_um=WRAPPER.die_um, macros=core.SRAMS, ir_mV=3.390, pin=PIN)


# ----- reading
@cache
def frozen():
    """{file of the archive: its hash and size} as the freeze recorded them."""
    return json.loads(g9.show(PIN, f"{RUNS}{FREEZE}/meta.json"))["archive_files"]


def archived(name):
    data = (ARCHIVE / name).read_bytes()
    require(digest(data) == frozen()[name]["sha256"], f"{name} is not the frozen file")
    return data


def library():
    return lc.library(*("\n".join(g9.wsl("cat", path).decode() for path in paths) for paths in (core.LEFS, [LIBERTY])))


def constraints(text, **env):
    """What an SDC file sets, as {(command, words, options)}. A Tcl interpreter without files and programs reads it."""
    import tkinter
    tcl, found = tkinter.Tcl(), set()

    def number(word):
        return float(word) if re.fullmatch(r"-?[\d.]+", word) else word

    def command(name, *words):
        if name.startswith(("get_", "all_", "current_")):
            return words[0] if words else name
        words, plain, options = list(words), [], {}
        while words:
            word = words.pop(0)
            if word in ("-clock", "-name", "-period", "-through"):
                options[word] = number(words.pop(0))
            elif word.startswith("-") and not isinstance(number(word), float):
                options[word] = True
            else:
                plain.append(number(word))
        if name == "create_clock":
            plain.append(options.pop("-period"))
        limits = [k for k in ("-max", "-min") if k in options] or ["-max", "-min"]
        if name in ("set_input_delay", "set_output_delay", "set_input_transition", "set_clock_latency"):
            for limit in limits:                            # without -max and -min a value holds for both
                found.add((name, tuple(plain), tuple(sorted(({k: v for k, v in options.items() if k not in ("-max", "-min")} | {limit: True}).items()))))
        elif name != "puts":
            found.add((name, tuple(plain), tuple(sorted(options.items()))))
        return ""
    tcl.eval("interp create -safe sdc")
    tcl.createcommand("command", command)
    for name in ("create_clock get_ports get_clocks all_clocks all_outputs current_design puts set_clock_latency set_clock_transition set_clock_uncertainty "
                 "set_input_delay set_input_transition set_load set_max_fanout set_max_transition set_multicycle_path set_output_delay "
                 "set_propagated_clock set_timing_derate").split():
        tcl.eval(f"interp alias sdc {name} {{}} command {name}")
    # OpenSTA reads the [*] of a port name without braces as an index and not as a command.
    tcl.call("interp", "eval", "sdc", r"""proc unknown {args} {
        if {[regexp {^(\*|\d+)$} $args]} {return "\[$args\]"}
        error "invalid command name \"$args\""
    }""")
    try:
        for name, value in env.items():
            tcl.call("interp", "eval", "sdc", f"set ::env({name}) {value}")
        tcl.call("interp", "eval", "sdc", text)
    except tkinter.TclError as error:
        raise ValueError(f"SDC: {error}") from None
    return found


# ----- the receipts
def manifest(runs):
    """Every file of the three receipts, and every script they name, is the committed one."""
    count = {}
    for run in (SIGNOFF, CVC, MAGIC):
        files = dict(runs[run])
        meta = json.loads(files.pop("meta.json"))
        require({name: digest(data) for name, data in files.items()} == (meta.get("files") or meta["file_sha256"]), f"{run}: other files than its manifest")
        count[run] = len(files)
        scripts = {WRAPPER_FILES + name: sha for name, sha in meta.get("scripts_sha256", {}).items()}
        commit = PIN
        if run == SIGNOFF:
            scripts = {name: sha for sha, name in (line.split() for line in files["scripts.sha256"].decode().splitlines())}
            commit = meta["commit"]
            require(meta["dirty"] == [], "sign-off with uncommitted changes")
        require({name: digest(data) for name, data in core.committed(commit, *scripts).items()} == scripts, f"{run}: a script is not the committed one")
        count[run + " scripts"] = len(scripts)
    return count


def reports(runs):
    """The hardware's verdict against the metrics, and the values that only a report has."""
    files, checks = runs[SIGNOFF], json.loads(runs[SIGNOFF]["verdict.json"])["checks"]
    result = core.verdict(files, WRAPPER)
    for group in ("lvs", "lvs_bad"):
        final = core.unpacked(files, f"lvs/{group}.netgen.rpt").decode().split("Final result:")[-1]
        require(checks[f"{group}:netgen_final_result"]["value"] in final, f"{group}: the Netgen report ends with {final.strip()[:60]}")
    text = files["ir/irdrop.rpt"].decode()
    drops = {net: float(v) for net, v in re.findall(r"^Net +: (\w+)\n(?:.+\n)*?Worstcase IR drop: (\S+) V", text, re.M)}
    power, = {float(v) for v in re.findall(r"^Total power +: (\S+) W", text, re.M)}
    metrics = WRAPPER.drop(json.loads(files[f"metrics/{TAG}_ir.json"]))
    said, timed = checks["ir:worst_drop_by_net"]["value"], json.loads(files[f"metrics/{TAG}_sta.json"])["power__total"]
    require(drops == said and all(abs(drops[net] - metrics[net]) < 1e-5 for net in WRAPPER.nets), "supply drop")
    require(abs(power / timed - 1) < .05, f"the drop was computed for {power} W and timing says {timed} W")
    return result | dict(static_drop_V=metrics, power_W=dict(supply_run=power, timing_run=timed))


def timing(runs, netlist):
    """The timing check of the core audit. The reset is timed here as well: its paths are taken out of the reports and checked first."""
    files, reset = dict(runs[SIGNOFF]), {}
    flops = {netlist[netlist.rfind(";", 0, pin.start()):pin.start()].split()[2] for pin in re.finditer(r"\.(?:RESET|SET)_B\(", netlist)}
    for rc, (name, kind) in product(g9.CORNERS, (("checks.rpt", "max"), ("setup.rpt.gz", "max"), ("hold.rpt.gz", "min"))):
        name = f"sta/{rc}_{name}"
        head, *paths = re.split(r"^(?=Startpoint: )", core.unpacked(files, name.removesuffix(".gz")).decode(), flags=re.M)
        resets = [path for path in paths if "\nPath Group: asynchronous\n" in path]
        ends = {re.search(r"^Endpoint: (\S+)", path, re.M)[1] for path in resets}
        require(all(path.startswith("Startpoint: wb_rst_i ") for path in resets) and (ends < flops if "checks" in name else ends == flops), f"{name}: paths of the reset")
        reset[name] = g9.paths("".join(resets), kind, core.CLOCK_NS)["ws_ns"]
        require(reset[name] > 0, f"{name}: reset")
        text = (head + "".join(path for path in paths if path not in resets)).encode()
        files[name] = gzip.compress(text, 0) if name.endswith(".gz") else text
    return core.timing(files, d=WRAPPER) | dict(flops_with_a_reset_pin=len(flops), reset_slack_ns=min(reset.values()))


def limits(runs, official):
    """The constraints are those of the Caravel template, and where they differ they are stricter."""
    text = runs[SIGNOFF]["sdc/constraints_reviewed.sdc"].decode()
    require("set_" not in runs[SIGNOFF]["sdc/timing_extra.tcl"].decode(), "the timing script changes constraints")
    # The template takes these from the settings of the flow: 1.5 ns from its config.json, the others from the defaults of OpenLane.
    want = constraints(official, CLOCK_PORT="wb_clk_i", CLOCK_PERIOD=core.CLOCK_NS, SYNTH_DRIVING_CELL="x", SYNTH_DRIVING_CELL_PIN="x", SYNTH_CLOCK_UNCERTAINTY=.25,
                       SYNTH_CLOCK_TRANSITION=.15, SYNTH_TIMING_DERATE=.05, MAX_TRANSITION_CONSTRAINT=1.5, MAX_FANOUT_CONSTRAINT=10)
    have = constraints(text, DERATE=5)                      # as in the run with a derate of 5 percent
    relaxed = {row for row in want if row[0] == "set_multicycle_path"}
    missing, added = want - have - relaxed, have - want
    require({row[0] for row in missing} == {"set_max_fanout"} and not added, f"constraints differ: {sorted(map(str, missing | added))[:3]}")
    require(have - constraints(text) == {row for row in have if row[0] == "set_timing_derate"}, "the derate changes more than the derate")
    return dict(equal=len(want & have), left_out_to_be_stricter=len(relaxed), not_a_timing_limit=["set_max_fanout"])


def fill(runs):
    """The fill check of the core audit, and the steps before and after it, by hash and in time."""
    files, big = runs[SIGNOFF], core.large(runs[SIGNOFF], TAG)
    result = core.fill(files, WRAPPER)
    clip, joined, fom, made = (json.loads(files[f"fill/{name}.json"]) for name in ("die_clip", "filled", "fom_repair", "inputs"))
    gds, deck = big[f"gds/{TOP}.gds"], made.pop("sky130_fill_interaction_wp.drc")
    require((clip["base_sha256"], joined["base_sha256"], fom["input_sha256"]) == (gds, gds, clip["output_fill_sha256"]), "the fill was clipped for another layout")
    steps = [clip["input_fill_sha256"], clip["output_fill_sha256"], fom["output_sha256"], json.loads(files["fill/li_repair.json"])["output_fill_sha256"],
             result["final_fill_sha256"], joined["fill_sha256"], joined["composite_sha256"], digest(core.unpacked(files, "fill/fill_beol.rdb"))]
    del made["sky130A-GDS-dense-FOM-c.tech"]
    require([row["sha256"] for row in made.values()] == steps and steps[-2:] == [big["fill/final_fill/filled.gds.gz"], big["fill/reports/fill_beol.rdb"]],
            "the interlayer DRC read another layout")
    times = [deck["modified"], *(row["modified"] for row in made.values())]
    require(times == sorted(times), "a step of the fill is older than its input")
    require(deck["sha256"] == CORE_DECK, "another DRC deck than the one of the core")
    return result | dict(clipped_layers=len(clip["removed_outside_die"]), deck_sha256=deck["sha256"])


CORE_DECK = "2afff2abd430857f18c5f0da4ae3c30d83fc3ea42b44e4f7d0bb869646cfb3af"     # compared line by line in the audit of the core


def electromigration(runs, raw):
    """The largest current of every layer from the raw reports. It must be allowed even for the narrowest legal wire and one via cut."""
    result, cut = core.electromigration(runs[SIGNOFF], WRAPPER), {"met1->met2": "via", "met2->met3": "via2", "met3->met4": "via3", "met4->met5": "via4"}
    screen, worst = json.loads(runs[SIGNOFF]["em/em_screen.json"])["nets"], (0, None)
    for net, text in raw.items():
        most, rows = {}, text.splitlines()[1:]
        for first, _, _, second, _, _, current in (row.split(",") for row in rows):
            layer = first if first == second else "->".join(sorted((first, second)))
            most[layer] = max(most.get(layer, 0), abs(float(current)) * 1000)
        said = {part.split()[0]: row["current_mA"] for part, row in screen[net].items()}
        require(most.keys() == said.keys() and all(abs(most[k] - said[k]) < 1e-9 for k in most), f"{net}: other currents in the raw report")
        for layer, current in most.items():
            allowed = core.EM_LIMITS[cut[layer]] if layer in cut else core.EM_LIMITS[layer] * NARROWEST[layer]
            worst = max(worst, (current / allowed, f"{net} {layer}"))
    require(worst[0] < 1, f"current too large: {worst}")
    return result | dict(resistors=sum(text.count("\n") - 1 for text in raw.values()), worst_ratio_with_narrowest_wires=round(worst[0], 4), at=worst[1])


def pads(runs):
    """Pin map, pad modes and the official check of the output enables, pad by pad."""
    rows = {row["port"]: row for row in csv.DictReader(runs["pinmap"].decode().splitlines())}
    modes = {int(n): int(value, 16) for n, value in re.findall(r"^USER_CONFIG_GPIO_(\d+)_INIT 13'h(\w+)", runs[SIGNOFF]["precheck/gpio_defines.report"].decode(), re.M)}
    text = runs[CVC]["precheck/lvs/outputs/reports/cvc.oeb.report"].decode()
    table = {int(n): (oeb.replace(" ", ""), mode) for n, oeb, mode in re.findall(r"^ +(\d+) / +\d+ /[^|]*\|[^|]*\|[^|]*\|[^|]*\|([^|]*)\| (\w+) *$", text, re.M)}
    require(modes.keys() == set(range(5, 38)) and table.keys() == set(range(38)), "pads")
    for n in range(38):
        out, row = n in PADS, rows[f"mprj_io[{n}]"]
        name = PADS.get(n) or INPUT_PADS.get(f"io_in[{n}]")
        require((row["wrapper_direction"], row["oeb_reset"], row["oeb_active"]) == (("output", "1", "0") if out else ("input", "1", "1")), f"pin map of pad {n}")
        require(name is None and row["signal"] not in {*PADS.values(), *INPUT_PADS.values()} or row["signal"] == name, f"signal of pad {n}")
        # Bit 0 of the mode: the management side owns the pad, so our output enable cannot drive it. 0x1808 is a user output.
        require(n < 5 or (modes[n] == 0x1808 if out else modes[n] & 1), f"mode of pad {n}")
        require(table[n][0] == ("vssd*//vccd*" if out else "vccd*/vccd*/vccd*") and ("OUTPUT" in table[n][1]) == out, f"output enable of pad {n}")
    require(text.rstrip().endswith("No warnings or errors detected"), "warnings of the output enable check")
    return dict(pads=38, outputs=len(PADS))


def precheck(runs, facts):
    """The official checks from their raw reports. The ones that fail may fail only because of the SRAM."""
    files, markers = runs[SIGNOFF], {}
    for run in (SIGNOFF, CVC, MAGIC):
        for name in [name for name in runs[run] if name.endswith("gds.info")]:
            require(runs[run][name].decode().split()[-1] == facts["gds_sha1"], f"{name}: another layout was checked")
    for name in files:
        if name.startswith("precheck/") and name.endswith(".xml"):
            check = Path(name).stem
            markers[check] = Counter((item.findtext("category").strip("'"), item.findtext("cell")) for item in ET.fromstring(files[name]).iter("item"))
            total = [files[n] for n in files if n.endswith(f"/{check}.total")]
            require(all(int(value) == markers[check].total() for value in total), f"{check}: total")
    beol = markers.pop("klayout_beol_check")
    require(len(markers) == 6 and not any(markers.values()) and int(files["precheck/xor/logs/xor_check.total"]) == 0, "markers in the official checks")
    require({rule for rule, _ in beol} == {"MR_mcon.CON.10"} and {cell for _, cell in beol} <= set(facts["sram_structures"]), "a BEOL marker outside the SRAM")
    said = json.loads(files["precheck/precheck.json"])
    require(set(said["not_passed"]) == {"klayout_beol", "oeb", "openram_sram_check"} and len(said["passed"]) == 12, "list of official checks")
    require(f"Found {len(facts['sram_structures'])} OpenRAM cell(s)" in said["openram_sram_check"]["detail"], "OpenRAM cells")
    # The electrical check sees the SRAM as an empty box, so its outputs seem to float.
    cases = json.loads(runs[CVC]["cases/cases.json"])
    official = cases["cases"]["erc_official"]
    require(cases["macro_output_nets_used"] == facts["sram_outputs_used"] == official["on_macro_outputs"] and official["elsewhere"] == []
            and cases["cases"]["erc_declared"]["total"] == 0 and official["total"] == 2 * official["floating_nets"], "electrical rule check")
    require(all(row["total"] > 0 if "total" in row else row["messages"] != ["No warnings or errors detected"]
                for name, row in cases["cases"].items() if row["changed"] not in ("nothing", "macro outputs declared as driven")), "a fault was not found")
    # Magic, an optional check: metal closer than 0.4 um to a wide shape. It reads a simplified outline of the SRAM. We measured the drawn metal.
    report = runs[MAGIC]["magic/outputs/reports/magic_drc_check.drc.report"].decode()
    boxes = [tuple(map(float, row)) for row in re.findall(r"^ (\S+) (\S+) (\S+) (\S+)$", report, re.M)]
    require("COUNT: 2" in report and boxes == [tuple(box) for box in MAGIC_MARKERS] and "met4.5b" in report, "Magic markers")
    require(all(gap > .4 for gap in facts["real_gap_um"]), "metal too close to the SRAM")
    real = [row.split("\t") for row in runs[MAGIC]["controls/magic_real_sram.tsv"].decode().splitlines()]
    require([int(row[2]) for row in real if row[0] == "real"] == [0, 0] and any(int(row[2]) for row in real if row[0] == "real_control"), "Magic with the drawn SRAM")
    return dict(passed=said["passed"] + ["oeb"], not_passed=dict(openram_sram_check=len(facts["sram_structures"]), klayout_beol=beol.total()),
                optional_not_passed=dict(magic_drc=len(boxes), gap_to_the_drawn_metal_um=facts["real_gap_um"]), electrical_findings_from_the_empty_sram=official["total"])


MAGIC_MARKERS = [(1797.990, 2253.030, 1798.080, 2253.120), (1797.975, 2407.020, 1798.080, 2407.025)]       # um


def delays(runs, cells):
    """The signed-off core with the delays of three corners: right at 25 MHz, and wrong when the clock is too fast."""
    result = {}
    for corner, run in DELAYS.items():
        meta, log = json.loads(runs[run]["meta.json"]), runs[run]["check.log"].decode()
        require((meta["corner"], meta["period_ns"]) == (corner, core.CLOCK_NS) and "Timing violation" not in log, f"{corner}: timing violations")
        # One block of the delay file is not a cell. It holds the delays of the wires.
        require(meta["sdf"]["cell_blocks_kept"] == cells["with_delays"] + 1 and meta["sdf"]["sram_cell_blocks_dropped"] == core.SRAMS, f"{corner}: cells without delays")
        simulated = {name: float(value) for name, value in re.findall(r"^PROBE (\S+) (\S+) ps", log, re.M)}
        require(simulated and all(0 <= meta["delay_probe_expected_ps"][name] - value < 1 for name, value in simulated.items()), f"{corner}: the delays did not arrive")
        result[corner] = core.gate_level(runs, simulated=run) | dict(probe_ps=simulated)
    words = lambda run: re.findall(r"^OUT \d+ (\w+)", runs[run]["check.log"].decode(), re.M)
    hop = len(words(core.GATE_RTL)) // result["tt_nom"]["hops"]
    for period, run in TOO_FAST.items():
        meta = json.loads(runs[run]["meta.json"])
        wrong, violations = words(run)[:hop] != words(core.GATE_RTL)[:hop], runs[run]["check.log"].count(b"Timing violation in scope")
        require((meta["corner"], meta["period_ns"]) == ("ss_max", period) and (wrong or violations), f"{period} ns: the control passed")
        result[f"ss_max at {period} ns"] = dict(first_hop_wrong=wrong, timing_violations=violations)
    return result


def freeze(runs, hashes):
    """The archive is what both receipts name, and the RTL is what our H2T target pins."""
    meta = json.loads(runs[FREEZE]["meta.json"])
    require(hashes == {name: row["sha256"] for name, row in meta["archive_files"].items()}, "a file of the archive changed")
    named = {f"{part}/{line.split()[1]}": line.split()[0] for part, run in (("core_so3", core.SIGNOFF), ("wrapper_ws3", SIGNOFF))
             for line in runs[run]["large_artifacts.sha256"].decode().splitlines()}
    require(named == hashes, "the archive differs from the receipts")
    rtl = {name: digest(data) for name, data in core.committed(PIN, *meta["rtl_sha256"], *meta["pin_map_sha256"]).items()}
    require(rtl == meta["rtl_sha256"] | meta["pin_map_sha256"] and rtl[RTL] == RTL_SHA256, "RTL or pin map")
    pinned = {f"v2/{name}": sha for name, sha in g9.h2t_sources(PIN)["sha256"].items()}
    require(pinned.items() <= rtl.items(), "RTL that our target does not pin")
    proof = json.loads(runs[SIGNOFF]["equiv.json"])         # the hardware's proof of the shell
    require((proof["verdict"], proof["wrapper"]["sha256"], proof["rtl_sha256"], proof["controls_detected"]) ==
            ("PROVED", hashes[NETLIST], RTL_SHA256, True), "proof of the wrapper")
    return dict(files=len(hashes), bytes=sum(row["bytes"] for row in meta["archive_files"].values()), rtl_files=len(meta["rtl_sha256"]),
                proof_of_the_shell_points=proof["shell"]["proven"], that_proof_used_the_signed_core=proof["core"]["sha256"] == hashes[CORE_NETLIST])


# ----- the netlists
def trivial(logic, name):
    """Fillers, diodes, buffers and constants: cells that `Logic.source` looks through, or that do nothing."""
    master = logic.cells[name][0]
    return re.search(r"__(fill|decap|tap|diode|conb)", master) or [re.sub(r"[()]", "", f) for f in logic.function.get(master, {}).values()] == ["A"]


def shell(inner, outer):
    """`outer` holds the core `inner` with nothing changed, and the gates around it do what the RTL of the wrapper says."""
    cells, all_cells = ({name for name in logic.cells if not trivial(logic, name)} for logic in (inner, outer))
    inputs = lambda logic, name: ((pin, net) for pin, net in logic.cells[name][1].items() if pin.split("[")[0] not in logic.outputs[logic.cells[name][0]])
    compared = 0
    for name in cells:
        require(name in all_cells and outer.cells[name][0] == inner.cells[name][0], f"{name} of the core is another cell in the wrapper")
        for pin, net in inputs(inner, name):
            source = inner.source(net)
            source = CORE_PORTS.get(source[1], source) if source not in (0, 1) and source[0] == "port" else source
            found = outer.source(outer.cells[name][1][pin])
            require(found == source, f"{name}/{pin} hangs on {found} instead of {source}")
            compared += 1
    # Every output of the wrapper, as the RTL has it: a signal of the core, the same but only when active, or a constant.
    debug = [f"{word}[{bit}]" for word in ("debug_status", "fault_pc", "fault_addr", "trap_cause") for bit in range(32)]
    signal, value = lambda name: inner.source(name), lambda known, source: source if source in (0, 1) else known[source]
    rules = {"wbs_ack_o": (signal("wbs_ack_o"), None)} | {f"wbs_dat_o[{n}]": (signal(f"wbs_dat_o[{n}]"), None) for n in range(32)}
    rules |= {f"user_irq[{n}]": (0, None) for n in range(3)} | {f"la_data_out[{n}]": (signal(name), "and") for n, name in enumerate(debug)}
    for n in range(38):
        rules |= {f"io_out[{n}]": (signal(PADS[n]) if n in PADS else 0, None), f"io_oeb[{n}]": (ACTIVE, "not") if n in PADS else (1, None)}
    require(rules.keys() == {port for port, way in outer.ports.items() if way == "output"}, "outputs of the wrapper")
    for port, (source, how) in rules.items():
        sources, table = outer.cone(port, cells)
        names = list({*sources, *(s for s in (source, ACTIVE if how == "and" else source) if s not in (0, 1))})
        for bits in product((0, 1), repeat=len(names)):
            known = dict(zip(names, bits))
            want = value(known, source) & known.get(ACTIVE, 1) if how == "and" else 1 - known[ACTIVE] if how == "not" else value(known, source)
            require(table[tuple(known[s] for s in sources)] == want, f"{port} does not do what the RTL says")
    # The four flops behind `active`, the inverter of the reset, and what the inputs without timing reach.
    pin = lambda name, pin: outer.source(outer.cells[name][1][pin])
    for n in range(4):
        name = f"wrap_release_{n}"
        require(outer.cells[name][0].startswith("sky130_fd_sc_hd__dfrtp") and (pin(name, "D"), pin(name, "CLK"), pin(name, "RESET_B")) ==
                ((f"wrap_release_{n - 1}", "Q") if n else 1, ("port", "wb_clk_i"), RESET), f"{name} is connected differently")
    require(outer.cone(outer.cells[RESET[0]][1][RESET[1]], cells) == ([("port", "wb_rst_i")], {(0,): 1, (1,): 0}), "reset")
    readers = {}
    for name in all_cells:
        for where, net in inputs(outer, name):
            readers.setdefault(outer.source(net), []).append((name, where))
    timed = re.compile(r"wb_(clk|rst)_i|wbs_\w+_i(\[\d+\])?")
    used = {source[1] for source in readers if source not in (0, 1) and source[0] == "port"}
    require({name for name in used if not timed.fullmatch(name)} == set(INPUT_PADS), "inputs of the wrapper")
    # Each input pad ends in the synchronizers of the RTL: flops of their own, each of which feeds one other flop and nothing else.
    clocked = {name for name in all_cells if {"CLK", "CLK_N", "GATE", "GATE_N", "clk0"} & outer.cells[name][1].keys()}

    def reached(source):
        found, todo = set(), [source]
        for source in todo:
            for name, where in readers.get(source, ()):
                if name in clocked:
                    found.add((name, where))
                else:
                    todo += [(name, out) for out in outer.outputs[outer.cells[name][0]]]
        return found
    first = [flop for pad in INPUT_PADS for flop in reached(("port", pad))]
    second = [flop for name, _ in first for flop in reached((name, "Q"))]
    require(all(len(flops) == len(dict(flops)) == SYNCHRONIZERS and {where for _, where in flops} == {"D"} for flops in (first, second)),
            "an input pad without a synchronizer")
    macros = [name for name, (master, _) in outer.cells.items() if master == SRAM]
    return dict(cells_of_the_core=len(cells), pins_compared=compared, cells_of_the_shell=len(all_cells - cells), outputs_evaluated=len(rules), synchronizers=len(first),
                sram_outputs_used=sum(source in readers for name in macros for source in ((name, f"dout{p}[{b}]") for p in (0, 1) for b in range(32))))


def powered(plain, full):
    """The netlist for LVS is the timed netlist with every supply pin on the right net. Only cells without signals are new."""
    for name, (master, pins) in full.items():
        supply = {pin: net for pin, net in pins.items() if pin in SUPPLY}
        signals = {pin: net for pin, net in pins.items() if pin not in SUPPLY}
        require(len(supply) >= 2 and all(SUPPLY[pin] == net for pin, net in supply.items()), f"supply of {name}")
        require(plain.get(name, (master, {})) == (master, signals), f"{name} differs in the powered netlist")
    require(plain.keys() <= full.keys(), "a cell is missing in the powered netlist")
    return dict(cells=len(full), without_signals=len(full) - len(plain))


# ----- the three big jobs, each in its own process
def shell_job():
    _, outputs, function = library()
    inner, outer = (lc.Logic(*lc.verilog(archived(name).decode(), top), outputs, function) for name, top in ((CORE_NETLIST, core.TOP), (NETLIST, TOP)))
    result = shell(inner, outer)

    def changed(name, master=None, **pins):
        old = outer.cells.get(name, (None, {}))
        return lc.Logic(outer.cells | {name: (master or old[0], old[1] | pins)}, outer.ports, outer.aliases, outputs, function)
    mux = next(name for name, (master, pins) in inner.cells.items() if "__mux2_" in master and pins["A0"] != pins["A1"])
    pins, (bit, (gate, _)) = outer.cells[mux][1], next((n, s) for n in range(128) if (s := outer.source(f"la_data_out[{n}]")) not in (0, 1))
    result["refused"] = [
        refused(f"{mux}/A", shell, inner, changed(mux, A0=pins["A1"], A1=pins["A0"])),
        refused(f"la_data_out[{bit}]", shell, inner, changed(gate, B="wrap_one")),
        refused("io_oeb[", shell, inner, changed("wrap_oeb_inv", A="wrap_q2")),
        refused("wrap_release_2", shell, inner, changed("wrap_release_2", D="wrap_q0")),
        refused("another cell in the wrapper", shell, inner, changed(mux, "sky130_fd_sc_hd__mux2_8")),
        refused("hangs on ('port', 'wb_rst_i')", shell, inner, changed(RESET[0], "sky130_fd_sc_hd__buf_8", X=outer.cells[RESET[0]][1]["Y"])),
        refused("reset", shell, inner, changed(RESET[0], A="wbs_we_i")),
        refused("inputs of the wrapper", shell, inner, changed("extra", "sky130_fd_sc_hd__inv_2", A="la_oenb[5]", Y="extra")),
        refused("without a synchronizer", shell, inner, changed("extra", "sky130_fd_sc_hd__dfxtp_2", D="io_in[10]", CLK="wb_clk_i", Q="extra"))]
    kinds = Counter(master for master, _ in inner.cells.values())
    # A cell has a delay when it drives something: not fillers and diodes, and constants never switch.
    with_delays = sum(n for master, n in kinds.items() if not re.search(r"__(fill|decap|tap|diode|conb)", master) and master != SRAM)
    return result | dict(with_delays=with_delays)


def lvs_job():
    plain = lc.verilog(archived(NETLIST).decode(), TOP)[0]
    signed, ports, _ = lc.verilog(archived(POWERED).decode(), TOP)
    drawn, names = lc.spice(gzip.decompress(archived(EXTRACTED)).decode("latin1"), TOP)
    result = lc.same_circuit(signed, drawn, ports, names) | dict(powered=powered(plain, signed))
    placed = {name: row[0] for name, row in lc.def_components(archived(DEF).decode()).items()}
    require(placed == {name: master for name, (master, _) in signed.items()}, "the placed cells are not those of the netlist")
    gate = next(name for name, (_, pins) in drawn.items() if {"A1", "B1"} <= pins.keys() and pins["A1"] != pins["B1"])
    master, pins = drawn[gate]
    test = lambda **new: refused("without a partner", lc.same_circuit, signed, drawn | {gate: (master, pins | new)}, ports, names)
    other = next(name for name, (kind, _) in signed.items() if kind.endswith("__inv_2"))
    result["refused"] = ["swapped pins: " + test(A1=pins["B1"], B1=pins["A1"]), "open wire: " + test(A1="nowhere"),
                         refused("supply", powered, plain, signed | {other: (signed[other][0], signed[other][1] | dict(VPB="vssd1"))}),
                         refused("differs in the powered", powered, plain, signed | {other: (signed[other][0], signed[other][1] | dict(A="vccd1"))})]
    return result


def official_cells(cells):
    """Every structure of the layout is the one of the PDK, and the SRAM is the OpenRAM macro without the strip that was cut out."""
    pdk, sram = (g9.wsl("cat", path) for path in (CELL_GDS, SRAM_GDS))
    require(digest(sram) == json.loads(g9.show(PIN, "final/design/source_identity.json"))[f"macros/vendor/{SRAM}.gds"], "not the OpenRAM macro as it was received")
    source = lc.gds(pdk)[1] | lc.gds(sram)[1]
    on_met2 = lambda head: (dict(head).get(0x0D), dict(head).get(0x0E)) == (b"\0\x45", b"\0\x14")
    met2 = lambda cell: [points for head, points in cell if on_met2(head)]

    def check(cells):
        same = 0
        for name, cell in cells.items():
            if name.startswith("VIA_") or cell == source.get(name):
                same += not name.startswith("VIA_")
                continue
            require(name in source and name.startswith(SRAM), f"{name} is not the cell of the PDK")
            if name == TRIMMED:                             # merged shapes, so compare the metal itself
                cut = lc.uncommon(met2(source[name]), met2(cell))
                rest = [{item for item in part if not on_met2(item[0])} for part in (source[name], cell)]
                box = tuple(f(part[i] for part in cut) for i, f in enumerate((min, min, max, max)))
                area = sum((x1 - x0) * (y1 - y0) for x0, y0, x1, y1 in cut)
                require(rest[0] == rest[1] and box == TRIMMED_STRIP and area == (box[2] - box[0]) * (box[3] - box[1]), f"{name}: other changes than the strip")
            else:
                require(set(cell) == set(source[name]), f"{name} is not the part of the OpenRAM macro")     # copies on top of each other were removed
        return same
    same = check(cells)
    some, part = next(name for name in cells if name.startswith("sky130_fd_sc_hd__") and cells[name]), SRAM + "_wordline_driver_array"
    less = lambda name: cells | {name: Counter(list(cells[name].elements())[1:])}
    return dict(same_as_in_the_pdk=same, without_doubled_parts=sum(not n.startswith("VIA_") for n in cells) - same - 1, met2_strip_removed_um2=(TRIMMED_STRIP[2] - TRIMMED_STRIP[0]) * TRIMMED_STRIP[3] / 1e6,
                refused=[refused("not the cell of the PDK", check, less(some)), refused("not the part", check, less(part)), refused("other changes", check, less(TRIMMED))])


def drawing_job():
    size, _, _ = library()
    text, data = archived(DEF).decode(), archived(GDS)
    timed, places, pins = lc.def_drawing(text, size), lc.def_components(text), lc.def_pins(text)
    del text
    checked, cells = lc.gds(data, TOP)
    result = lc.same_drawing(timed, checked) | dict(cells_inside=official_cells(cells))
    # The pins of the wrapper must fit the chip around it. Its supply rings lie outside the area of the project.
    official, (width, height) = lc.def_pins(g9.wsl("cat", CARAVEL_PINS).decode()), (1000 * v for v in WRAPPER.die_um)
    ring = lambda boxes: sorted(box for box in boxes if box[3] < 0 or box[1] > width or box[4] < 0 or box[2] > height)
    supplies = {name for name in official if re.fullmatch(r"v[cds]{2}[ad][12]", name)}

    def fits(pins):
        require(pins.keys() == official.keys() and len(supplies) == 8 and all(ring(pins[n][1]) == ring(official[n][1]) != [] for n in supplies) and
                all(pins[n] == official[n] for n in pins.keys() - supplies), "the pins are not those of Caravel")
    fits(pins)
    # The drawn metal of the SRAM beside the two markers of Magic.
    metal = [tuple(f(corner[axis] for corner in ring) for f in (min, max) for axis in (0, 1)) for ring in lc.flat(cells, SRAM, (71, 20))]
    gaps = []
    for marker in MAGIC_MARKERS:
        x0, y0, x1, y1 = (round(1000 * v) for v in marker)
        near = [box[1:] for box in checked if box[0] == (71, 20) and box[1] < x1 + 500 and box[3] > x0 - 500 and box[2] < y1 + 500 and box[4] > y0 - 500]
        (sx, sy), = [(x, y) for master, x, y, turn in places.values() if master == SRAM and turn == "N"
                     and x <= x0 and x1 <= x + size[SRAM][0] and y <= y0 and y1 <= y + size[SRAM][1]]
        gaps.append(round(min(max(a[0] - c - sx, b0 + sx - a[2], 0) ** 2 + max(a[1] - d - sy, b1 + sy - a[3], 0) ** 2 for a in near for b0, b1, c, d in metal) ** .5 / 1000, 3))
    result["refused"] = []
    for what, reason, found, new in (("a wire 5 nm off", "the GDS alone has [((69, 20)", lambda key: key[0] == (69, 20) and key[4] - key[2] > 1000,
                                      lambda key: [(key[0], key[1] + 5, key[2], key[3] + 5, key[4])]),
                                     ("a missing via", "the DEF alone has [('VIA_", lambda key: str(key[0]).startswith("VIA_"), lambda key: [])):
        other, key = checked.copy(), next(filter(found, checked))
        del other[key]
        other.update(new(key))
        result["refused"].append(f"{what}: " + refused(reason, lc.same_drawing, timed, other))
    for name in ("io_out[9]", "vccd1"):                     # a pin and a supply ring moved by 5 nm
        way, boxes = pins[name]
        result["refused"].append(f"{name}: " + refused("not those of Caravel", fits, pins | {name: (way, [(k, a + 5, b, c + 5, d) for k, a, b, c, d in boxes])}))
    return result | dict(pins=len(pins), gds_sha1=hashlib.sha1(data).hexdigest(), sram_structures=sorted(lc.inside(cells, SRAM)), real_gap_um=gaps)


# What must be refused: check, receipts, file, old text, new text, and words of the refusal.
CONTROLS = [
    ("manifest", (MAGIC,), "distance/distance.txt", "1.050", "1.150", "other files than its manifest"),
    ("manifest", (SIGNOFF,), "meta.json", '"dirty": []', '"dirty": [" M x"]', "uncommitted"),
    ("reports", (SIGNOFF,), "lvs/lvs.netgen.rpt.gz", "Circuits match uniquely.", "Circuits match.", "not the file the verdict read"),
    ("reports", (SIGNOFF,), "verdict.json", '"value": 10.947', '"value": 11.947', "the metrics say"),
    ("timing", (SIGNOFF,), "sta/max_checks.rpt", "Startpoint: wb_rst_i ", "Startpoint: wbs_we_i ", "paths of the reset"),
    ("timing", (SIGNOFF,), "sta/nom_hold.rpt.gz", "Endpoint: wrap_release_2 ", "Endpoint: wrap_release_1 ", "paths of the reset"),
    ("timing", (SIGNOFF,), "sta/min_checks.rpt", "  user_clock2\n", "", "check_setup"),
    ("timing", (SIGNOFF,), "sta/nom_hold.rpt.gz", " 0.197906 ", " 0.297906 ", "slack arithmetic"),
    ("limits", (SIGNOFF,), "sdc/constraints_reviewed.sdc", "wbs_stb_i 4.13", "wbs_stb_i 3.13", "constraints differ"),
    ("limits", (SIGNOFF,), "sdc/constraints_reviewed.sdc", "set_load 0.19", "set_multicycle_path -setup 2 -through [get_ports wbs_we_i]\nset_load 0.19", "constraints differ"),
    ("limits", (SIGNOFF,), "sdc/constraints_reviewed.sdc", "set_load 0.19", "exec whoami\nset_load 0.19", "SDC: invalid command name"),
    ("limits", (SIGNOFF,), "sdc/timing_extra.tcl", "puts", "set_false_path -from x\nputs", "changes constraints"),
    ("corners", (SIGNOFF,), "pvt/ocv5.txt", "hold_ws=0.0151", "hold_ws=0.0951", "the derate helps"),
    ("layout", (SIGNOFF,), "meta.json", '"input_odb_sha256": "46b8', '"input_odb_sha256": "56b8', "input ODB"),
    ("fill", (SIGNOFF,), "fill/die_clip.json", '"output_fill_sha256": "ebd8', '"output_fill_sha256": "fbd8', "clipped for another layout"),
    ("fill", (SIGNOFF,), "fill/inputs.json", '"modified": 1797964624', '"modified": 1797963324', "older than its input"),
    ("fill", (SIGNOFF,), "fill/inputs.json", '"sha256": "2afff2ab', '"sha256": "3afff2ab', "another DRC deck"),
    ("fill", (SIGNOFF,), "fill/inputs.json", '"sha256": "c803c392', '"sha256": "d803c392', "read another layout"),
    ("electromigration", (SIGNOFF,), "em/em_screen.json", '"current_mA": 0.8439', '"current_mA": 0.7439', "em vccd1 met4"),
    ("netlist", (SIGNOFF,), f"metrics/{TAG}.json", '"design__instance__count": 409654', '"design__instance__count": 409653', "the netlist gives"),
    ("pads", ("pinmap",), "", "mprj_io[9],uart_tx,output,1,0", "mprj_io[9],uart_tx,output,1,1", "pin map of pad 9"),
    ("pads", ("pinmap",), "", "mprj_io[16],running", "mprj_io[16],boot_error", "signal of pad 16"),
    ("pads", (SIGNOFF,), "precheck/gpio_defines.report", "GPIO_10_INIT 13'h0c01", "GPIO_10_INIT 13'h1808", "mode of pad 10"),
    ("pads", (CVC,), "precheck/lvs/outputs/reports/cvc.oeb.report", "No warnings", "GPIO 9: Warning: no output\nWarnings", "warnings of the output enable"),
    ("precheck", (SIGNOFF,), "precheck/beol/logs/gds.info", "28520466", "38520466", "another layout was checked"),
    ("precheck", (SIGNOFF,), "precheck/beol/outputs/reports/klayout_beol_check.xml", f"<cell>{SRAM}_replica_column</cell>", f"<cell>{TOP}</cell>", "outside the SRAM"),
    ("precheck", (SIGNOFF,), "precheck/feol/outputs/reports/klayout_feol_check.xml", "<items>", "<items><item><category>'x'</category></item>", "total"),
    ("precheck", (CVC,), "cases/cases.json", '"elsewhere": []', '"elsewhere": ["x"]', "electrical rule check"),
    ("precheck", (MAGIC,), "magic/outputs/reports/magic_drc_check.drc.report", " 1797.990", " 1297.990", "Magic markers"),
    ("delays", (DELAYS["ss_max"],), "check.log", "OUT 32874 ffffff66", "OUT 32876 ffffff66", "netlist and RTL differ"),
    ("delays", (*DELAYS.values(), core.GATE_RTL), "check.log", "OUT 32874 ffffff66", "OUT 32874 ffffff67", "hop 0"),
    ("delays", (DELAYS["ff_min"],), "check.log", "PROBE clkbuf_regs_0_core_clk ", "PROBE clkbuf_regs_0_core_clk 1", "the delays did not arrive"),
    ("delays", (DELAYS["tt_nom"],), "meta.json", '"cell_blocks_kept": 99235', '"cell_blocks_kept": 99234', "cells without delays"),
    ("freeze", (SIGNOFF,), "large_artifacts.sha256", "3a6f133a", "3a6f133b", "differs from the receipts"),
    ("freeze", (FREEZE,), "meta.json", '"sha256": "6231972817146b85', '"sha256": "7231972817146b85', "a file of the archive changed"),
    ("freeze", (SIGNOFF,), "equiv.json", '"verdict": "PROVED"', '"verdict": "FAILED"', "proof of the wrapper"),
]

FINDINGS = [
    "The hardware's proof that the wrapper holds the core (equiv.json) used the netlist of routing run h2c_r106 and not the signed-off netlist of so3. "
    "We compared with the signed-off netlist and found no difference.",
    "The SRAM in the chip is not the unchanged OpenRAM macro. One strip of met2 (0.14 x 42.62 um, 5.9668 um2) in control_logic_r is missing. A script of week 25 "
    "(final/scripts/H0/week25_closure_scripts/trim_orphan_macro.py) removed it because it is connected to nothing. The H2C documents name the changed file but not the change.",
]
OPEN = [
    "The chip cannot be submitted as it is. The shuttle no longer accepts OpenRAM macros, and all 264 markers of its BEOL check are inside them.",
    "No DRC, extraction or timing tool was run again by us. Our netlist comparison starts from the netlist that Magic extracted. Below the cells it relies on the official LVS.",
    "The delays of the wires (SPEF) were not checked by us.",
    "The runs with delays cover the core. The wrapper was not simulated with delays.",
    "The SRAM macro has timing data for the typical corner only. 324 slew markers on SRAM pins remain in the slow corner.",
    "The optional Magic check has two markers. They lie beside the simplified outline of an SRAM. The drawn metal is more than 1 um away and the rule asks for 0.4 um.",
    "Power is an estimate of the tool. No silicon.",
]


def receipts():
    names = [SIGNOFF, CVC, MAGIC, FREEZE, core.SIGNOFF, core.GATE_RTL, *DELAYS.values(), *TOO_FAST.values()]
    return core.receipts(PIN, names) | dict(pinmap={"": g9.show(PIN, PINMAP)})


def checks(facts, hashes, texts):
    """{name: check of all receipts}. `facts` come from the three big jobs, `texts` are files that are not receipts."""
    one = lambda check, *more, **named: lambda runs: check(runs[SIGNOFF], *more, **named)
    return dict(manifest=manifest, reports=reports, timing=lambda runs: timing(runs, texts["netlist"]), limits=lambda runs: limits(runs, texts["sdc"]), corners=one(core.corners, None),
                layout=one(core.layout, d=WRAPPER), fill=fill, electromigration=lambda runs: electromigration(runs, texts["em"]),
                netlist=one(core.netlist, texts, d=WRAPPER), pads=lambda runs: pads(runs | dict(pinmap=runs["pinmap"][""])),
                freeze=lambda runs: freeze(runs, hashes), delays=lambda runs: delays(runs, facts()), precheck=lambda runs: precheck(runs, facts()))


def audit(runs):
    def hashed(name):
        with (ARCHIVE / name).open("rb") as file:
            return name, hashlib.file_digest(file, "sha256").hexdigest()
    with ProcessPoolExecutor(3) as pool, ThreadPoolExecutor(3) as threads:
        jobs = {job.__name__.removesuffix("_job"): pool.submit(job) for job in (shell_job, lvs_job, drawing_job)}
        names = sorted(str(path.relative_to(ARCHIVE)).replace("\\", "/") for path in ARCHIVE.rglob("*") if path.is_file() and path.name != "SHA256SUMS")
        hashes = threads.map(hashed, names)
        texts = dict(sdc=g9.wsl("cat", CARAVEL_SDC).decode(), netlist=archived(NETLIST).decode(), lef="\n".join(g9.wsl("cat", path).decode() for path in core.LEFS),
                     em={net: archived(f"wrapper_ws3/signoff/{TAG}/em/em-{net}.rpt").decode() for net in ("vccd1", "vssd1")})

        @cache
        def facts():
            return {k: v for job in ("shell", "drawing") for k, v in jobs[job].result().items()}
        run = checks(facts, dict(hashes), texts)
        result = {name: check(runs) for name, check in run.items()}
        core.corners(runs[SIGNOFF], result["timing"]["corners"])    # the typical corners must be the main run
        result["controls_refused"] = core.controls(runs, run, CONTROLS)
        result |= {name: job.result() for name, job in jobs.items()}
    result["drawing"]["sram_structures"] = len(result["drawing"]["sram_structures"])
    result["controls_refused"] += [f"{name}: {reason}" for name in jobs for reason in result[name].pop("refused")]
    result["controls_refused"] += [f"drawing: {reason}" for reason in result["drawing"]["cells_inside"].pop("refused")]
    return result


def main():
    g9.P = PROFILE                                          # the report readers of the G9 audit take their values from here
    folder = ROOT / "evidence" / datetime.now(timezone.utc).strftime(f"k8-h2c-wrapper-audit-%Y%m%dT%H%M%SZ-{uuid4().hex[:8]}")
    folder.mkdir()
    receipt = dict(run_id=folder.name, exit=1, evidence_level="ROUTED", hardware_commit=PIN, signoff=SIGNOFF,
                   scope="Independent audit of the final H2C chip (core so3 in the Caravel wrapper ws3). No silicon and no tool of the chip flow.",
                   software_sha256={p.name: digest(p.read_bytes()) for p in map(Path, (__file__, core.__file__, g9.__file__, lc.__file__))})
    try:
        result = audit(receipts())
        (folder / "audit.json").write_text(json.dumps(result, indent=1) + "\n", encoding="utf8", newline="\n")
        receipt.update(exit=0, findings=FINDINGS, open=OPEN)
        print(json.dumps({k: v for k, v in result.items() if k not in ("timing", "fill")}, indent=1))
    finally:
        receipt["files_sha256"] = {p.name: digest(p.read_bytes()) for p in folder.iterdir()}
        (folder / "receipt.json").write_text(json.dumps(receipt, indent=1) + "\n", encoding="utf8", newline="\n")
        print(folder.name, "exit", receipt["exit"])
    return receipt["exit"]


if __name__ == "__main__":
    sys.exit(main())
