"""2.0 user firmware: SDK build, FaultSim and the 2.0 RTL through the board's AXI loader, against an oracle.

The target identity comes from the locked manifest (`fv contract verify` checks), and each RTL file is
taken from the manifest's hardware commit and must match the manifest's `git_blob_sha256`. The bench
drives `fv2_board_impl` over AXI-Lite exactly as the PS host does: hold the SoC in reset, write every
(address, word) of the load list, release, push the input stream and read the result FIFO, CRC, counters
and identity registers. Two boots. Expected outputs come from plain Python integer arithmetic, not from
FaultSim or the RTL.
"""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import sys
import zlib
from uuid import uuid4

from run_rtl import ROOT, execute, hardware_blob, sha

sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "packages/fault-sdk"))
sys.path.insert(0, str(ROOT / "packages/fault-sim"))
from fv import CONTRACTS, read_json, verify_v2_targets  # noqa: E402
import build_v2  # noqa: E402
from core import run  # noqa: E402
from soc_v2 import V2Bus  # noqa: E402

EXAMPLE = ROOT / "examples/v2-zmmul/main.c"
DATA = [0, 1, 0xFFFFFFFF, 0x80000000, 0x7FFFFFFF, 0x00010001, 0xFF7F8001, 0x12345678,
        0xDEADBEEF, 0x01020304, 0x80808080, 0x7F7F7F7F, 0x0000FFFF, 0xFFFF0000, 0x55AA55AA, 0xC0FFEE00]
RTL_ORDER = ["v2/rtl/v1_zmmul_p/fault_v_pkg.sv", "v2/rtl/v1_zmmul_p/a_stream_pkg.sv"]
RTL_TAIL = ["v2/rtl/state/fv2_seq.sv", "v2/rtl/soc/fv2_soc.sv", "v2/rtl/fpga/sky130_sram_fpga.sv",
            "v2/rtl/board/fv2_board_impl.sv"]


def s32(value):
    return value - (1 << 32) if value & 0x80000000 else value


def oracle(words):
    """The example's outputs from Python integers (independent of FaultSim and the RTL)."""
    n, out, key = words[0], [], 0x9E3779B1
    salt = (0x243F6A88, 0x85A308D3, 0x13198A2E, 0x03707344)
    for i, x in enumerate(words[1:1 + n]):
        dot = sum(s32(((x >> (8 * i)) & 0xFF) << 24) // (1 << 24) * (s32(((key >> (8 * i)) & 0xFF) << 24) // (1 << 24))
                  for i in range(4))
        out += [(x * key) & 0xFFFFFFFF, ((s32(x) * s32(key)) >> 32) & 0xFFFFFFFF, (x * key) >> 32,
                ((s32(x) * key) >> 32) & 0xFFFFFFFF, dot & 0xFFFFFFFF]
        key = (key * 0x01000193 + x + salt[i & 3]) & 0xFFFFFFFF
    return out + [5 * n + 1]


def bench(original, loads, inputs, expected, regs):
    head = original[original.index("module tb_board"):original.index("    string fi,")].replace("32'hC02", "32'd4")
    return head + f"""
    localparam int LOADS = {len(loads)}, INPUTS = {len(inputs)}, RESULTS = {len(expected)};
    logic [31:0] load_addr[LOADS], load_word[LOADS], input_words[INPUTS];
    logic [31:0] value, status, level, stamp, word;
    integer sent;
    initial begin
        $readmemh("load_addr.hex", load_addr);
        $readmemh("load_word.hex", load_word);
        $readmemh("stream.hex", input_words);
        repeat (4) @(posedge clk);
        @(negedge clk); resetn = 1;
        axr(8'h3c, value); $display("V2_ID %08h", value);
        axr(8'h40, value); $display("V2_CAND %08h", value);
        axr(8'h44, value); $display("V2_PARAMS %08h", value);
        for (int boot = 0; boot < 2; boot++) begin
            axw(8'h00, 32'h2);
            for (int i = 0; i < LOADS; i++) begin
                axw(8'h08, load_addr[i]);
                axw(8'h0c, load_word[i]);
                do axr(8'h04, status); while (status[1]);
                if (status[7]) $fatal(1, "boot write rejected");
            end
            axw(8'h00, 32'h1);
            sent = 0;
            for (int poll = 0; poll < 400000; poll++) begin
                if (sent < INPUTS) begin
                    axr(8'h14, level);
                    for (int b = 0; b < 64 && b < 512 - level && sent < INPUTS; b++) begin
                        axw(8'h10, input_words[sent]); sent++;
                    end
                end
                axr(8'h04, status);
                if (status[0]) break;
            end
            axr(8'h38, value);
            $display("V2_BOOT %0d %08h %08h", boot, status, value);
            axr(8'h20, level); $display("V2_LEVEL %0d %0d", boot, level);
            axr(8'h30, value); $display("V2_COUNT %0d %0d", boot, value);
            axr(8'h34, value); $display("V2_CONSUMED %0d %0d", boot, value);
            axr(8'h2c, value); $display("V2_CRC %0d %08h", boot, value);
            for (int i = 0; i < level; i++) begin
                axr(8'h18, stamp); axr(8'h1c, word);
                $display("V2_OUT %0d %0d %0d %08h", boot, i, stamp, word);
            end
        end
        $display("V2_DONE");
        $finish;
    end
    initial begin #4s; $fatal(1, "watchdog expired"); end
endmodule
"""


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--hardware", required=True, type=Path)
    cli.add_argument("--verilator-wsl", default="Ubuntu-D")
    args = cli.parse_args()
    run_id = datetime.now(timezone.utc).strftime("k7-v2-sdk-%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    evidence, scratch = ROOT / "evidence" / run_id, ROOT / ".tooling" / run_id
    evidence.mkdir()
    scratch.mkdir()
    report = {"run_id": run_id, "exit": 1, "evidence_level": "SIM", "target": "fv2-pynq-k4_75",
              "scope": "2.0 user firmware: SDK build, FaultSim and 2.0 RTL via the board AXI loader, two boots"}
    try:
        status = verify_v2_targets(args.hardware)["fv2-pynq-k4_75"]
        entry = next(item for item in read_json((CONTRACTS / "target.lock.json").read_bytes())["v2_targets"]
                     if item["id"] == "fv2-pynq-k4_75")
        manifest = read_json((CONTRACTS / entry["manifest"]).read_bytes())
        report.update(hardware_commit=entry["hardware_commit"], contract_sha256=entry["contract_sha256"],
                      target_status=status["status"])
        wsl = ["wsl", "-d", args.verilator_wsl]
        directory = execute([*wsl, "--", "wslpath", "-a", scratch.as_posix()], scratch, "wslpath").strip()
        linux = [*wsl, "--cd", directory, "--"]
        (scratch / "main.c").write_bytes(EXAMPLE.read_bytes())
        (scratch / "fault_v_isa.h").write_bytes((ROOT / "packages/fault-sdk/fault_v_isa.h").read_bytes())
        image, imem, dmem, loads = build_v2.build(scratch, ["main.c"], execute, manifest, entry, linux=linux)
        report["image"] = image
        if not image["zmmul_instructions"] or not image["custom_instructions"] or not image["dmem_words"]:
            raise ValueError("the example compiled without Zmmul, custom-0 or initialized DMEM data")
        inputs = [len(DATA), *DATA]
        expected = oracle(inputs)
        report["oracle_sha256"] = sha(b"".join(word.to_bytes(4, "little") for word in expected))

        bus = V2Bus(manifest, inputs)
        bus.load(image["dmem_base"], dmem)
        commits, halt = run(imem, bus, base=image["entry"], max_steps=200000, extensions={"zmmul"})
        sim = {"halt_cause": halt[0], "program_status": bus.program_status, "retired": len(commits),
               "consumed": bus.consumed, "outputs_match_oracle": bus.output == expected}
        report["faultsim"] = sim
        if (halt[0], bus.program_status, bus.consumed) != (9, 1, len(inputs)) or bus.output != expected:
            raise ValueError(f"FaultSim differs from the oracle: {sim}")
        no_zmmul = V2Bus(manifest, inputs)
        no_zmmul.load(image["dmem_base"], dmem)
        _, halt_v1 = run(imem, no_zmmul, base=image["entry"], max_steps=200000)
        report["faultsim_without_zmmul_halt"] = halt_v1[0]
        if halt_v1[0] != 1:
            raise ValueError("the v1 decoder accepted a Zmmul instruction")

        # Exactly the HDL files the bitstream was built from, in the manifest's (build) order.
        bound = manifest["bitstream_sources"]
        paths = [name for name in bound if name.endswith((".sv", ".v"))]
        if paths[:2] != RTL_ORDER or not set(RTL_TAIL) <= set(paths):
            raise ValueError("manifest bitstream sources lack the expected 2.0 SoC files")
        staged = {}
        for name in paths:
            raw = hardware_blob(args.hardware, entry["hardware_commit"], name)
            if name not in bound or sha(raw) != bound[name]["git_blob_sha256"]:
                raise ValueError(f"RTL source not bound by the manifest: {name}")
            staged[name] = sha(raw)
            if name.endswith("/fv2_soc.sv"):
                # Verilator 5.020 rejects unused input defaults on this wrapper's ports (as in the K4 runner).
                raw = raw.replace(b"sin_valid = 1'b0", b"sin_valid").replace(b"sin_data = 32'd0", b"sin_data")
                report["verilator_staged_soc_sha256"] = sha(raw)
            (scratch / Path(name).name).write_bytes(raw)
        report["rtl_sources_sha256"] = staged
        tb = hardware_blob(args.hardware, entry["hardware_commit"], "v2/verify/board/tb_board.sv").decode("ascii")
        (scratch / "load_addr.hex").write_text("".join(f"{a:08x}\n" for a, _ in loads), encoding="ascii")
        (scratch / "load_word.hex").write_text("".join(f"{w:08x}\n" for _, w in loads), encoding="ascii")
        (scratch / "stream.hex").write_text("".join(f"{w:08x}\n" for w in inputs), encoding="ascii")
        (scratch / "tb_board.sv").write_text(bench(tb, loads, inputs, expected, manifest), encoding="ascii")
        (scratch / "top.sv").write_text("module top; tb_board #(.CPU_REQ_REG(1),.CPU_REQ_DEC(1)) t(); endmodule\n",
                                        encoding="ascii")
        sources = [*(Path(name).name for name in paths), "tb_board.sv", "top.sv"]
        execute([*linux, "verilator", "--binary", "--timing", "-Wno-fatal", "-j", "4", "--top-module", "top",
                 *sources], scratch, "verilator-build", timeout=600)
        output = execute([*linux, "./obj_dir/Vtop"], scratch, "verilator-run", timeout=600)

        def grab(tag):
            return re.findall(rf"^{tag} (.+?)\r?$", output, re.MULTILINE)

        regs = manifest["board"]["expected_registers"]
        identity = {"ID": grab("V2_ID"), "CAND_ID": grab("V2_CAND"), "PARAMS": grab("V2_PARAMS")}
        report["registers"] = identity
        if (identity["ID"] != [f"{int(regs['ID'], 16):08x}"] or identity["CAND_ID"] != [f"{regs['CAND_ID']:08x}"]
                or identity["PARAMS"] != [f"{int(regs['PARAMS'], 16):08x}"]):
            raise ValueError(f"identity registers differ from the manifest: {identity}")
        crc = zlib.crc32(b"".join(word.to_bytes(4, "little") for word in expected))
        boots = []
        for boot in range(2):
            line = [item.split() for item in grab("V2_BOOT") if item.startswith(f"{boot} ")]
            outs = [int(item.split()[3], 16) for item in grab("V2_OUT") if item.startswith(f"{boot} ")]
            stamps = [int(item.split()[2]) for item in grab("V2_OUT") if item.startswith(f"{boot} ")]
            value = {tag: [item.split()[1] for item in grab(tag) if item.startswith(f"{boot} ")]
                     for tag in ("V2_COUNT", "V2_CONSUMED", "V2_CRC")}
            status_word = int(line[0][1], 16)
            record = {"status": line[0][1], "program_status": line[0][2], "outputs": len(outs),
                      "count": value["V2_COUNT"], "consumed": value["V2_CONSUMED"], "crc": value["V2_CRC"],
                      "halt_cause": (status_word >> 16) & 255, "matches_oracle": outs == expected,
                      "stamps_increase": all(a < b for a, b in zip(stamps, stamps[1:]))}
            boots.append(record)
            if (not status_word & 1 or status_word & 0xE0 or record["halt_cause"] != 9
                    or int(line[0][2], 16) != 1 or outs != expected or value["V2_CRC"] != [f"{crc:08x}"]
                    or value["V2_COUNT"] != [str(len(expected))] or value["V2_CONSUMED"] != [str(len(inputs))]
                    or not record["stamps_increase"]):
                raise ValueError(f"RTL boot {boot} differs: {record}")
        if "V2_DONE" not in output:
            raise ValueError("the RTL bench did not finish")
        report.update(exit=0, rtl_boots=boots, fifo_crc32=f"{crc:08x}")
    except (OSError, RuntimeError, ValueError, KeyError, StopIteration) as error:
        report["error"] = str(error)
    for path in scratch.iterdir():
        if path.is_file() and (path.suffix in {".stdout", ".stderr", ".json", ".hex", ".c", ".h", ".ld", ".S", ".map"}
                               or path.name in {"tb_board.sv", "top.sv", "imem.bin", "dmem.bin", "firmware.elf"}):
            (evidence / path.name).write_bytes(path.read_bytes())
    report["files_sha256"] = {path.name: sha(path.read_bytes()) for path in sorted(evidence.iterdir())}
    (evidence / "receipt.json").write_text(json.dumps(report, indent=2) + "\n", encoding="ascii", newline="\n")
    print(json.dumps({key: report[key] for key in ("run_id", "exit", "error") if key in report}))
    return report["exit"]


if __name__ == "__main__":
    raise SystemExit(main())
