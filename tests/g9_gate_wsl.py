"""WSL side of tests/audit_g9_gate.py (stdlib only, read-only). Prints one JSON object.

Reads one sign-off tree. The run is <tree>/runs/<name of the tree> and the top module comes from its resolved.json, so
H2 so2 and later H2C runs need no change here. Recomputes the average-EM screen from the raw psm resistor reports with
limits read from the PDK tech LEF and power-strap widths read from the final DEF, hashes the PDK/macro/netlist
identities and counts SRAM macro instances. With --em-dir NAME it screens <so2>/NAME instead of <so2>/em (em_saif = the workload-activity rerun)
and reports the worst static IR drop from the v-<net>.csv node voltages.
Usage: python3 g9_gate_wsl.py <so2 dir> <fv2_asic root> [--inject-current MA] [--em-dir NAME]
"""
import hashlib
import json
import re
import sys
from pathlib import Path

CUTS = {("li1", "met1"): "mcon", ("met1", "met2"): "via", ("met2", "met3"): "via2", ("met3", "met4"): "via3",
        ("met4", "met5"): "via4"}
ORDER = ["li1", "met1", "met2", "met3", "met4", "met5"]
MACRO = "sky130_sram_2kbyte_1rw1r_32x512_8"


def digest(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def lef_limits(text):
    """DCCURRENTDENSITY AVERAGE per LAYER block (metal: mA/um, cut: mA per cut)."""
    limits, layer = {}, None
    for line in text.splitlines():
        m = re.match(r"\s*LAYER\s+(\S+)\s*$", line)
        if m:
            layer = m[1]
            continue
        m = re.match(r"\s*END\s+(\S+)\s*$", line)
        if m and m[1] == layer:
            layer = None
            continue
        m = re.match(r"\s*DCCURRENTDENSITY\s+AVERAGE\s+([0-9.]+)\s*;", line)
        if m:
            if layer is None or layer in limits:
                raise ValueError(f"unexpected DCCURRENTDENSITY at layer {layer}")
            limits[layer] = float(m[1])
    return limits


def def_strap_widths(path):
    """Minimum non-zero routed width per (net, metal layer) in SPECIALNETS, in um."""
    widths, dbu, net, inside = {}, None, None, False
    with open(path) as f:
        for line in f:
            if dbu is None:
                m = re.match(r"UNITS DISTANCE MICRONS (\d+)", line)
                if m:
                    dbu = int(m[1])
            if line.startswith("SPECIALNETS"):
                inside = True
                continue
            if line.startswith("END SPECIALNETS"):
                break
            if not inside:
                continue
            m = re.match(r"\s*-\s+(\S+)", line)
            if m:
                net = m[1]
            for layer, width in re.findall(r"(?:ROUTED|NEW)\s+(met[1-5]|li1)\s+(\d+)", line):
                w = int(width)
                if w and net in ("VPWR", "VGND"):
                    key = (net, layer)
                    widths[key] = min(widths.get(key, w), w)
    if not dbu:
        raise ValueError("DEF units missing")
    return {f"{n}/{l}": w / dbu for (n, l), w in widths.items()}


def em_screen(report, net, limits, widths, inject=None):
    worst, rows = {}, 0
    with open(report) as f:
        header = f.readline().strip().split(",")
        if header[0] != "Node0 Layer" or header[-1] != "Current":
            raise ValueError("unexpected EM report header")
        lines = list(f)
    if inject is not None:  # negative control: one extra via resistor carrying `inject` mA
        lines.append(f"met1,1.0,1.0,met2,1.0,1.0,{inject / 1e3:.6e}\n")
    for line in lines:
        a, _, _, b, _, _, current = line.strip().split(",")
        ma = abs(float(current)) * 1e3            # report current is in A
        rows += 1
        if a == b:
            key, allowed = a, limits[a] * widths[f"{net}/{a}"]
        else:
            pair = tuple(sorted((a, b), key=ORDER.index))
            key = f"{pair[0]}->{pair[1]}"
            allowed = limits[CUTS[pair]]
        ratio = ma / allowed
        if key not in worst or ratio > worst[key]["ratio"]:
            worst[key] = {"current_mA": ma, "allowed_mA": allowed, "ratio": ratio}
    return worst, rows


def ir_drop_mv(path, net, nominal=1.8):
    """Worst static IR drop in mV from a psm node-voltage CSV (VPWR: nominal - min V; VGND: max V)."""
    with open(path) as f:
        header = f.readline().strip().split(",")
        if header[-1] != "Voltage":
            raise ValueError("unexpected voltage CSV header")
        volts = [float(line.rsplit(",", 1)[1]) for line in f if line.strip()]
    return round(((nominal - min(volts)) if net == "VPWR" else max(volts)) * 1e3, 4), len(volts)


def count_macros(path):
    pattern = re.compile(r"^\s*" + MACRO + r"\s+\S+\s*\(")
    with open(path) as f:
        return sum(1 for line in f if pattern.match(line))


def main(argv):
    so2, root = Path(argv[0]), Path(argv[1])
    inject = float(argv[argv.index("--inject-current") + 1]) if "--inject-current" in argv else None
    emdir = so2 / (argv[argv.index("--em-dir") + 1] if "--em-dir" in argv else "em")
    run = so2 / "runs" / so2.name
    resolved = json.loads((run / "resolved.json").read_text())
    final, top = run / "final", resolved["DESIGN_NAME"]
    pdk_root = Path(str(resolved["PDK_ROOT"]).replace("/work", str(root), 1))
    tlef = pdk_root / resolved["PDK"] / "libs.ref" / resolved["STD_CELL_LIBRARY"] / "techlef" / (
        resolved["STD_CELL_LIBRARY"] + "__nom.tlef")
    limits = lef_limits(tlef.read_text())
    deffile = final / f"def/{top}.def"
    widths = def_strap_widths(deffile)
    em = {}
    for net in ("VPWR", "VGND"):
        worst, rows = em_screen(emdir / f"em-{net}.rpt", net, limits, widths, inject)
        drop, nodes = ir_drop_mv(emdir / f"v-{net}.csv", net)
        em[net] = {"resistors": rows, "worst": worst, "ir_drop_mV": drop, "ir_nodes": nodes}
    ratios = [v["ratio"] for n in em.values() for v in n["worst"].values()]
    out = {
        "resolved_json_sha256": digest(run / "resolved.json"),
        "pdk_root": resolved["PDK_ROOT"], "pdk": resolved["PDK"], "std_cell_library": resolved["STD_CELL_LIBRARY"],
        "tlef": str(tlef), "tlef_sha256": digest(tlef), "limits": limits,
        "def_sha256": digest(deffile), "strap_min_width_um": widths,
        "em_files_sha256": {p.name: digest(p) for p in sorted(emdir.iterdir()) if p.is_file()},
        "em_dir": emdir.name, "em": em, "worst_ratio": max(ratios), "em_pass": max(ratios) <= 1.0,
        "netlist_sha256": digest(final / f"nl/{top}.nl.v"),
        "h2_sram_instances": count_macros(final / f"nl/{top}.nl.v"),
        "macros_sha256": {p.name: digest(p) for p in sorted((root / "macros").glob(MACRO + "*")) if p.is_file()},
    }
    print(json.dumps(out))


if __name__ == "__main__":
    main(sys.argv[1:])
