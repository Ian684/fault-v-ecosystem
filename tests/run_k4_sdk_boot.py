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
    tools = cli.add_mutually_exclusive_group(required=True)
    tools.add_argument("--vivado", type=Path)
    tools.add_argument("--verilator-wsl")
    mode = cli.add_mutually_exclusive_group()
    mode.add_argument("--telemetry", action="store_true", help="Build the Scenario A K4 result FIFO variant")
    mode.add_argument("--recovery", action="store_true", help="Run the Scenario C fault and recovery workload")
    mode.add_argument("--cooperative", action="store_true", help="Compile and run Scenario C cooperative inference")
    mode.add_argument("--model", choices=("kws10_primary_flat", "pu3_gap"),
                      help="Compile a frozen Scenario B model for the K4 input and result FIFOs")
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
        inputs = b""
        expected = ()
        if args.telemetry or args.model or args.cooperative or args.recovery:
            from run_rtl import load_profile
            from run_sdk_smoke import module_at
            profile, _ = load_profile("fv1-asic-core")
            builder = module_at("k4_sdk_builder", ROOT / "packages/fault-sdk/build_soc.py")
            source_file = ROOT / "examples/scenario-a/main.c"
            includes = (ROOT / "packages/fault-sdk/fault_v_job.h",)
            flags = ("-DFV_SCENARIO_A_K4_TELEMETRY",)
            expected = (0x04030201, 0x0403FEFF, 14, 2)
            if args.model:
                from run_scenario_b_gpio import prepare
                original, oracle, _, parameters, sample = prepare(args.hardware, args.model, scratch, profile)
                inputs = parameters + sample
                inputs += bytes(-len(inputs) % 4)
                expected = (*[value & 0xffffffff for value in oracle["logits"]], oracle["class"], ord("N"))
                source_file = ROOT / "examples/scenario-b/gpio_model.c"
                nn = ROOT / "packages/fault-nn"
                includes = (scratch / "model.c", scratch / "scenario_input.h", nn / "fault_nn.c", nn / "fault_nn.h")
                flags = ("-DFAULT_NN_V1_PACKED", "-DFV_K4_FIFO")
                report.update(model=args.model, model_sha256=original["model_sha256"], input_sha256=sha(sample),
                              parameter_sha256=sha(parameters), stream_payload_bytes=len(parameters)+len(sample))
                (scratch / "stream.hex").write_text("".join(f"{int.from_bytes(inputs[i:i+4], 'little'):08x}\n"
                                                          for i in range(0, len(inputs), 4)), encoding="ascii")
                (scratch / "stream.bin").write_bytes(inputs)
            if args.cooperative or args.recovery:
                from run_os_v1 import MIXES, prepare_inference
                model_receipt = ROOT / "evidence/k4-os-model-fit-20261204T100125Z-30784f6b/receipt.json"
                models, digest = prepare_inference(model_receipt, scratch)
                speech, bearing = MIXES["balanced"]
                expected = (len(models[0]["vectors"]), len(models[1]["vectors"]), speech, bearing, 1024)
                report.update(scenario="C", models_sha256=digest, expected_counts=expected)
                source_file = ROOT / "examples/cooperative-runtime/inference.c"
                package = ROOT / "packages/fault-os"
                includes = (scratch / "models.h", package / "fault_os.c", package / "fault_os.h",
                            package / "fault_os_job.c", package / "fault_os_job.h",
                            ROOT / "packages/fault-sdk/fault_v_job.h")
                flags = ("-DFV_K4_FIFO", f"-DFV_OS_SPEECH_INPUTS={speech}", f"-DFV_OS_BEARING_INPUTS={bearing}")
                if args.recovery:
                    source_file = ROOT / "examples/cooperative-runtime/jobs.c"
                    includes = tuple(item for item in includes if item != scratch / "models.h")
                    flags = ("-DFV_K4_FIFO", "-DFV_OS_LIVE_ERROR",
                             f"-DFV_OS_CONFLICT_STATUS={5 << profile['mmio']['job_status_bits']['cause_lsb']}u")
                    expected = (256, 10)
                    report.update(scenario="C-recovery", expected_counts=expected)
            rom, _ = builder.build(ROOT, scratch, execute, "riscv64-unknown-elf", profile,
                                   application=source_file, extra_sources=(*includes, ROOT / "packages/fault-sdk/fault_v_isa.h"),
                                   compiler_runtime=True, cflags=(*flags, "-save-temps=obj"))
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
            raw = blob(name)
            if args.verilator_wsl and name == "v2/rtl/soc/fv2_soc.sv":
                # This wrapper wires both ports. Verilator 5.020 rejects unused input defaults.
                raw = raw.replace(b"sin_valid = 1'b0", b"sin_valid").replace(b"sin_data = 32'd0", b"sin_data")
                report["verilator_staged_soc_sha256"] = sha(raw)
            (scratch / Path(name).name).write_bytes(raw)
        original = blob("v2/verify/board/tb_board.sv").decode("ascii")
        bench = original[original.index("module tb_board"):original.index("    string fi,")]
        bench = bench.replace("32'hC02", "32'd4")
        bench += """
    localparam int WORDS = SDK_WORDS;
    logic [31:0] image[WORDS];
    logic [31:0] id, cand, value, status, level, stamp, fifo_crc;
    localparam bit TELEMETRY = SDK_TELEMETRY;
    localparam int RESULTS = SDK_RESULTS, INPUT_WORDS = SDK_INPUTS;
    localparam logic [31:0] EXPECTED [RESULTS] = '{SDK_EXPECTED};
    logic [31:0] input_words[INPUT_WORDS > 0 ? INPUT_WORDS : 1];
    integer sent;
    logic [31:0] in_level;
    initial begin
        $readmemh("sdk.hex", image);
        if (INPUT_WORDS > 0) $readmemh("stream.hex", input_words);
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
            sent = 0;
            for (int poll=0; poll<2000000; poll++) begin
                if (sent < INPUT_WORDS) begin
                    axr(8'h14, in_level);
                    for (int batch=0; batch<128 && batch<512-in_level && sent<INPUT_WORDS; batch++) begin
                        axw(8'h10, input_words[sent]);
                        sent++;
                    end
                end
                if (TELEMETRY) repeat (256) @(posedge clk);
                axr(8'h04, status);
                if (status[0]) break;
            end
            if (!status[0])
                $display("SDK_K4_STALLED sent=%0d pc=%08h", sent, dut.g_soc.u_soc.pc);
            axr(8'h38, value);
            $display("SDK_K4 %0d %08h %08h", boot, status, value);
            if (!status[0] || status[7:5] != 0 || status[23:16] != 9 || value != 1)
                $fatal(1, "SDK firmware did not halt with success");
            if (TELEMETRY) begin
                axr(8'h20, level);
                if (level != RESULTS) $fatal(1, "unexpected FIFO output length");
                axr(8'h34, value);
                if (value != INPUT_WORDS) $fatal(1, "unexpected consumed input words");
                axr(8'h2c, fifo_crc);
                $display("SDK_K4_CRC %0d %08h", boot, fifo_crc);
                for (int i=0; i<RESULTS; i++) begin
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
        #8s;
        $fatal(1, "watchdog expired");
    end
endmodule
"""
        bench = bench.replace("SDK_WORDS", str(len(words))).replace("SDK_TELEMETRY", str(int(bool(expected))))
        bench = bench.replace("SDK_RESULTS", str(len(expected) or 1)).replace("SDK_INPUTS", str(len(inputs)//4))
        bench = bench.replace("SDK_EXPECTED", ", ".join(f"32'h{word:08x}" for word in expected or (0,)))
        (scratch / "tb_board.sv").write_text(bench, encoding="ascii")
        (scratch / "top.sv").write_text("module top; tb_board #(.CPU_REQ_REG(1),.CPU_REQ_DEC(1)) t(); endmodule\n",
                                        encoding="ascii")
        sources = [*(Path(name).name for name in paths), "tb_board.sv", "top.sv"]
        if args.verilator_wsl:
            wsl = ["wsl", "-d", args.verilator_wsl]
            directory = execute([*wsl, "--", "wslpath", "-a", scratch.as_posix()], scratch, "wslpath").strip()
            command = [*wsl, "--cd", directory, "--"]
            execute([*command, "verilator", "--binary", "--timing", "-Wno-fatal", "-j", "4",
                     "--top-module", "top", *sources], scratch, "verilator-build", timeout=240)
            output = execute([*command, "./obj_dir/Vtop"], scratch, "verilator-run", timeout=420)
        else:
            def tool(name):
                return str(args.vivado.absolute() / (name + ".bat"))
            execute([tool("xvlog"), "-sv", *sources], scratch, "xvlog")
            execute([tool("xelab"), "top", "-s", "sdk_k4"], scratch, "xelab")
            output = execute([tool("xsim"), "sdk_k4", "-runall"], scratch, "xsim", timeout=240)
        captured = re.findall(r"^SDK_K4 ([01]) ([0-9a-f]+) ([0-9a-f]+)\r?$", output, re.MULTILINE)
        if "SDK_K4_DONE" not in output or "Fatal:" in output or len(captured) != 2:
            raise ValueError("SDK did not complete both AXI-loaded RTL boots")
        if expected:
            import zlib
            telemetry = re.findall(r"^SDK_K4_FIFO ([01]) (\d+) (\d+) ([0-9a-f]+)\r?$", output, re.MULTILINE)
            crcs = re.findall(r"^SDK_K4_CRC ([01]) ([0-9a-f]+)\r?$", output, re.MULTILINE)
            crc = zlib.crc32(b"".join(word.to_bytes(4, "little") for word in expected))
            if ([(int(a), int(b), int(d, 16)) for a, b, _, d in telemetry] !=
                    [(boot, index, word) for boot in range(2) for index, word in enumerate(expected)]
                    or [(int(a), int(b, 16)) for a, b in crcs] != [(0, crc), (1, crc)]):
                raise ValueError("FIFO or CRC differs from the independent oracle")
            report.update(telemetry=telemetry, fifo_crc32=crc)
        report.update(exit=0, source_run=None if expected else SOURCE, firmware_sha256=sha(rom), boots=captured,
                      scope="K4 RTL AXI loader, PSTAT and FIFO." if expected else "K4 RTL AXI word loader and PSTAT.")
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as error:
        report["error"] = str(error)
    for path in scratch.iterdir():
        if path.is_file() and (path.suffix in {".stdout", ".stderr", ".json", ".hex", ".bin", ".c", ".h", ".elf", ".map"}
                               or path.name in {"tb_board.sv", "top.sv"}):
            (evidence / path.name).write_bytes(path.read_bytes())
    report["upstream_source_sha256"] = staged
    report["files_sha256"] = {path.name: hashlib.sha256(path.read_bytes()).hexdigest() for path in evidence.iterdir()}
    (evidence / "receipt.json").write_text(json.dumps(report, indent=2) + "\n", encoding="ascii", newline="\n")
    print(run, report.get("error", report.get("boots")))
    return report["exit"]


if __name__ == "__main__":
    raise SystemExit(main())
