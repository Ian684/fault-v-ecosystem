"""Re-run frozen UART packets on pinned v1 RTL, retaining raw XSim output."""
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
HW = "E:/Codex/Fault_V2_Diamond/fault-v"
BIN = Path("D:/Xilinx/Vivado/2022.2/bin")
PIN = "78ac5dafed39086dcfbdd36641ed08dff7d4b1d8"
RUNS = ("123835Z-2d8ac8ae", "123835Z-2ea98f4c", "125443Z-2580e588",
        "125443Z-42f6843b", "131012Z-5097b9e7")


def archive(run):
    return ROOT / "evidence" / ("k3-cc-v1-20261207T" + run)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def simulate(out, work, run_clks=180000):
    bench = ROOT / "tests/rtl/tb_soc_dma.sv"
    shutil.copy(bench, work)
    wrapper = work / "o01.sv"
    wrapper.write_text("""`timescale 1ns/1ps
module o01;
  tb_soc_dma #(.CLKS(16), .RUN_CLKS(@RUN_CLKS@), .TRACE_TIMING(1), .TRACE_PROFILE(1)) tb();
  bit started = 0;
  always @(posedge tb.clk)
    if (!tb.running) started <= 0;
    else if (!started && tb.dut.u_soc.imem_req_valid && tb.dut.u_soc.imem_req_ready) begin
      started <= 1;
      $display("O01_FETCH %0d %0d", tb.run_number, tb.timing.cycles+1);
    end
endmodule
""".replace("@RUN_CLKS@", str(run_clks)), encoding="ascii")
    files = json.loads((archive(RUNS[0]) / "app/rtl/xvlog.json").read_bytes())["command"][2:-2]
    hashes = {}
    for name in files:
        folder = "macros" if name == "model.v" else "rtl"
        path = f"final/design/{folder}/{name}"
        (work / name).write_bytes(subprocess.check_output(["git", "-C", HW, "show", PIN + ":" + path]))
        hashes[path] = digest(work / name)
    hashes[bench.name] = digest(bench)
    hashes[wrapper.name] = digest(wrapper)
    (out / "sources.json").write_text(json.dumps(hashes, indent=2), encoding="ascii")

    def invoke(tool, name, *args):
        with (out / (name + ".log")).open("xb") as log:
            subprocess.run([BIN / (tool + ".bat"), *args], cwd=work, stdout=log,
                           stderr=subprocess.STDOUT, timeout=1800, check=True)

    invoke("xvlog", "compile", "--sv", *files, bench.name, wrapper.name)
    invoke("xelab", "elaborate", "o01", "-s", "o01", "--mt", "off")
    for run in RUNS:
        for name in ("packet.hex", "packet_size.txt"):
            shutil.copy(archive(run) / "app/rtl" / name, work)
        invoke("xsim", run, "o01", "-runall")


if __name__ == "__main__":
    destination = ROOT / "evidence" / sys.argv[1]
    destination.mkdir()
    with tempfile.TemporaryDirectory(dir=ROOT) as tmp:
        simulate(destination, Path(tmp))
