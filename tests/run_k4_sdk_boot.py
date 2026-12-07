"""Exercise Scenario A's SDK ROM through the pinned K4 AXI loader in RTL."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import subprocess
from uuid import uuid4

from run_rtl import ROOT, execute, hardware_blob, sha

COMMIT = "6ac09b8be99bc274d81e01d0cca7c3265d91eb29"
SOURCE = "k8-scenario-a-v1-20261207T054209Z-e772d5ba"


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--hardware", required=True, type=Path)
    cli.add_argument("--vivado", required=True, type=Path)
    cli.add_argument("--telemetry", action="store_true", help="Build the Scenario A K4 result FIFO variant")
    args = cli.parse_args()
    run = datetime.now(timezone.utc).strftime("k8-k4-sdk-boot-%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    evidence = ROOT / "evidence" / run
    scratch = ROOT / ".tooling" / run
    evidence.mkdir()
    scratch.mkdir()
    staged = {}

    def blob(name):
        binary = hardware_blob(args.hardware, COMMIT, name)
        staged[name] = sha(binary)
        return binary

    report = {"run_id": run, "upstream_commit": COMMIT, "exit": 1, "evidence_level": "SIM"}
    try:
        source = ROOT / "evidence" / SOURCE
        sdk = json.loads((source / "receipt.json").read_bytes())
        rom = (source / "app/firmware.bin").read_bytes()
        if sdk["exit"] or sha(rom) != sdk["firmware_sha256"] or len(rom) % 4:
            raise ValueError("SDK ROM identity differs from Scenario A")
        if args.telemetry:
            from run_rtl import load_profile
            from run_sdk_smoke import module_at
            profile, _ = load_profile("fv1-asic-core")
            builder = module_at("k4_sdk_builder", ROOT / "packages/fault-sdk/build_soc.py")
            rom, _ = builder.build(ROOT, scratch, execute, "riscv64-unknown-elf", profile,
                                   application=ROOT / "examples/scenario-a/main.c",
                                   extra_sources=tuple(ROOT / "packages/fault-sdk" / item for item in
                                                       ("fault_v_isa.h", "fault_v_job.h")),
                                   compiler_runtime=True, cflags=("-DFV_SCENARIO_A_K4_TELEMETRY", "-save-temps=obj"))
        words = [int.from_bytes(rom[i:i+4], "little") for i in range(0, len(rom), 4)]
        (scratch / "sdk.hex").write_text("".join(f"{value:08x}\n" for value in words), encoding="ascii")
        tree = subprocess.check_output(["git", "-C", str(args.hardware), "ls-tree", "-r", "--name-only", COMMIT,
                                       "v2/rtl/v1_zmmul_p"], text=True).splitlines()
        base = "v2/rtl/v1_zmmul_p/"
        packages = [base + name for name in ("fault_v_pkg.sv", "a_stream_pkg.sv")]
        paths = packages + [name for name in tree if name.endswith(".sv") and name not in packages
                            and not name.endswith("/fault_v_soc.sv")]
        paths += ["v2/rtl/" + name for name in (
            "feed/fv2_dot_engine2.sv", "state/fv2_ring_chk.sv", "bounds/fv2_cert_unit.sv",
            "state/fv2_seq.sv", "soc/fv2_mem.sv", "soc/fv2_mmio.sv", "soc/fv2_soc.sv",
            "fpga/sky130_sram_fpga.sv", "board/fv2_board_impl.sv")]
        for name in paths:
            (scratch / Path(name).name).write_bytes(blob(name))
        original = blob("v2/verify/board/tb_board.sv").decode("ascii")
        bench = original[original.index("module tb_board"):original.index("    string fi,")]
        bench = bench.replace("32'hC02", "32'd4")
        bench += """
    localparam int WORDS = SDK_WORDS;
    logic [31:0] image[WORDS];
    logic [31:0] id, cand, value, status, level, stamp, fifo_crc;
    localparam bit TELEMETRY = SDK_TELEMETRY;
    localparam logic [31:0] EXPECTED [4] = '{32'h04030201,32'h0403feff,32'd14,32'd2};
    initial begin
        $readmemh("sdk.hex", image);
        repeat (4) @(posedge clk);
        @(negedge clk); resetn = 1;
        axr(8'h3c, id);
        axr(8'h40, cand);
        if (id != 32'hF2B00100 || cand != 4) $fatal(1, "wrong K4 identity");
        for (int boot=0; boot<2; boot++) begin
            axw(8'h00, 32'h2);
            for (int i=0; i<WORDS; i++) begin
                axw(8'h08, 4*i);
                axw(8'h0c, image[i]);
                do axr(8'h04, status); while (status[1]);
                if (status[7]) $fatal(1, "boot write rejected");
            end
            axw(8'h00, 32'h1);
            for (int poll=0; poll<4096; poll++) begin
                axr(8'h04, status);
                if (status[0]) break;
            end
            axr(8'h38, value);
            $display("SDK_K4 %0d %08h %08h", boot, status, value);
            if (!status[0] || status[7:5] != 0 || status[23:16] != 9 || value != 1)
                $fatal(1, "SDK firmware did not halt with success");
            if (TELEMETRY) begin
                axr(8'h20, level);
                if (level != 4) $fatal(1, "unexpected FIFO output length");
                axr(8'h2c, fifo_crc);
                $display("SDK_K4_CRC %0d %08h", boot, fifo_crc);
                for (int i=0; i<4; i++) begin
                    axr(8'h18, stamp);
                    axr(8'h1c, value);
                    $display("SDK_K4_FIFO %0d %0d %0d %08h", boot, i, stamp, value);
                    if (value != EXPECTED[i]) $fatal(1, "incorrect FIFO telemetry");
                end
            end
        end
        $display("SDK_K4_DONE");
        $finish;
    end
    initial begin
        #100000000;
        $fatal(1, "watchdog expired");
    end
endmodule
"""
        bench = bench.replace("SDK_WORDS", str(len(words))).replace("SDK_TELEMETRY", str(int(args.telemetry)))
        (scratch / "tb_board.sv").write_text(bench, encoding="ascii")
        (scratch / "top.sv").write_text("module top; tb_board #(.CPU_REQ_REG(1),.CPU_REQ_DEC(1)) t(); endmodule\n",
                                        encoding="ascii")
        def tool(name):
            return str(args.vivado.absolute() / (name + ".bat"))
        execute([tool("xvlog"), "-sv", *(Path(name).name for name in paths), "tb_board.sv", "top.sv"], scratch, "xvlog")
        execute([tool("xelab"), "top", "-s", "sdk_k4"], scratch, "xelab")
        output = execute([tool("xsim"), "sdk_k4", "-runall"], scratch, "xsim")
        captured = re.findall(r"^SDK_K4 ([01]) ([0-9a-f]+) ([0-9a-f]+)\r?$", output, re.MULTILINE)
        if "SDK_K4_DONE" not in output or "Fatal:" in output or len(captured) != 2:
            raise ValueError("SDK did not complete both AXI-loaded RTL boots")
        if args.telemetry:
            import zlib
            telemetry = re.findall(r"^SDK_K4_FIFO ([01]) ([0-3]) (\d+) ([0-9a-f]+)\r?$", output, re.MULTILINE)
            crcs = re.findall(r"^SDK_K4_CRC ([01]) ([0-9a-f]+)\r?$", output, re.MULTILINE)
            expected = (0x04030201, 0x0403FEFF, 14, 2)
            crc = zlib.crc32(b"".join(word.to_bytes(4, "little") for word in expected))
            if ([(int(a), int(b), int(d, 16)) for a, b, _, d in telemetry] !=
                    [(boot, index, word) for boot in range(2) for index, word in enumerate(expected)]
                    or [(int(a), int(b, 16)) for a, b in crcs] != [(0, crc), (1, crc)]):
                raise ValueError("FIFO or CRC differs from the independent oracle")
            report.update(telemetry=telemetry, fifo_crc32=crc)
        report.update(exit=0, source_run=None if args.telemetry else SOURCE, firmware_sha256=sha(rom), boots=captured,
                      scope="K4 RTL AXI loader, PSTAT and FIFO." if args.telemetry else "K4 RTL AXI word loader and PSTAT.")
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as error:
        report["error"] = str(error)
    for path in scratch.iterdir():
        if path.is_file() and (path.suffix in {".stdout", ".stderr", ".json", ".hex"}
                               or path.name in {"tb_board.sv", "top.sv"}):
            (evidence / path.name).write_bytes(path.read_bytes())
    report["upstream_source_sha256"] = staged
    report["files_sha256"] = {path.name: hashlib.sha256(path.read_bytes()).hexdigest() for path in evidence.iterdir()}
    (evidence / "receipt.json").write_text(json.dumps(report, indent=2) + "\n", encoding="ascii", newline="\n")
    print(run, report.get("error", report.get("boots")))
    return report["exit"]


if __name__ == "__main__":
    raise SystemExit(main())
