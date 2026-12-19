"""Shared target selection for the 2.0 RTL runners (ADR 0041): the default fv2-pynq-k4_75 or the staged
second target fv2-pynq-h2t-k4_62. Each target is checked against its own RTL source list.
"""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fv import CONTRACTS, read_json, verify_v2_targets  # noqa: E402

DEFAULT = "fv2-pynq-k4_75"
SECOND = "fv2-pynq-h2t-k4_62"
RTL_ORDER = ["v2/rtl/v1_zmmul_p/fault_v_pkg.sv", "v2/rtl/v1_zmmul_p/a_stream_pkg.sv"]
RTL_TAIL = {
    DEFAULT: ["v2/rtl/state/fv2_seq.sv", "v2/rtl/soc/fv2_soc.sv", "v2/rtl/fpga/sky130_sram_fpga.sv",
              "v2/rtl/board/fv2_board_impl.sv"],
    SECOND: ["v2/rtl/h2t/fv2_seq.sv", "v2/rtl/h2t/fv2_soc.sv", "v2/rtl/h2t/h2t_csr.sv", "v2/rtl/h2t/h2t_clint.sv",
             "v2/rtl/fpga/sky130_sram_fpga.sv", "v2/rtl/board/fv2_board_impl.sv"],
}
# Sections the H2T manifest does not repeat: its boot is "as fv2-pynq-k4_75" (same PL wrapper and protocol).
INHERITED = ("stream", "counters")


def add_argument(cli):
    cli.add_argument("--target", default=DEFAULT, choices=sorted(RTL_TAIL),
                     help="2.0 target (default %(default)s; the second target is staged, ADR 0041)")


def load(target, hardware):
    """(entry, manifest, status, inherited) for a locked 2.0 target; manifest gets INHERITED sections from the default."""
    status = verify_v2_targets(hardware)[target]
    entries = {item["id"]: item for item in read_json((CONTRACTS / "target.lock.json").read_bytes())["v2_targets"]}
    entry = entries[target]
    manifest = read_json((CONTRACTS / entry["manifest"]).read_bytes())
    inherited = []
    if target != DEFAULT:
        base = read_json((CONTRACTS / entries[DEFAULT]["manifest"]).read_bytes())
        for key in INHERITED:
            if key not in manifest:
                manifest[key] = base[key]
                inherited.append(key)
    return entry, manifest, status, inherited


def rtl_paths(manifest, target):
    """The HDL files of the bitstream, in the manifest's (build) order, after checking the target's own SoC files."""
    paths = [name for name in manifest["bitstream_sources"] if name.endswith((".sv", ".v"))]
    if paths[:2] != RTL_ORDER or not set(RTL_TAIL[target]) <= set(paths):
        raise ValueError(f"manifest bitstream sources lack the expected {target} SoC files")
    return paths


def verilator_patch(name, raw, target):
    """The only source edits Verilator 5.020 needs; recorded by hash in each receipt (ADR 0023 rule).

    k4_75: fv2_soc.sv's unused input defaults are dropped. H2T: its fv2_soc.sv also gives uart_rx a default (idle
    high); Verilator rejects input defaults, so the default is dropped and the unchanged PL wrapper drives the pin
    idle high, the value the default stood for (the board has no UART RX pin).
    """
    if name.endswith("/fv2_soc.sv"):
        raw = raw.replace(b"sin_valid = 1'b0", b"sin_valid").replace(b"sin_data = 32'd0", b"sin_data")
        if target == SECOND:
            raw = raw.replace(b"input  logic uart_rx = 1'b1,", b"input  logic uart_rx,")
    if target == SECOND and name.endswith("/fv2_board_impl.sv"):
        if raw.count(b".gpio_in(2'b0),") != 2:
            raise ValueError("fv2_board_impl.sv: expected two SoC instances")
        raw = raw.replace(b".gpio_in(2'b0),", b".gpio_in(2'b0), .uart_rx(1'b1),")
    return raw
