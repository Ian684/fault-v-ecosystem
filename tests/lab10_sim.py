"""Scratch-only G10 image preparation and passive Verilator observer."""
import json
from pathlib import Path
import subprocess
import sys
import numpy as np

PIN = "e2cd0debe5d5331e9da0c381e1e5ef90f566e9d1"
RAW = "3b8adbd651f27814bcfad0301a6ee118a0fb2982"
HW = "E:/Codex/Fault_V2_Diamond/fault-v"
ROOT = Path(__file__).resolve().parents[1]
CACHE = Path(HW).parent / "data/derived/test_streams"


def git(*args):
    return subprocess.check_output(["git", "-c", "safe.directory="+HW, "-C", HW, *args])


def blob(path, pin=PIN):
    return git("show", pin+":v2/"+path)


def wsl(work, *args):
    return subprocess.run(["wsl", "-d", "Ubuntu-D", "-u", "anton", "--exec", *args],
                          cwd=work, capture_output=True, check=True).stdout


OBSERVER = """
`define CU dut.u_seq.g_cert.u_cert
    logic prev_idle = 0;
    always @(posedge clk) if (!rst) begin
        prev_idle <= `CU.idle;
        if (`CU.start) $display("START %0d %0d %0d",dut.u_seq.epoch_id,`CU.m1,`CU.sh1);
        if (`CU.cs == 1 && `CU.uj == 0) $display("X %0d %0d",`CU.x_f,`CU.x_val);
        if (`CU.step) $display("H %0d %0d",`CU.steps,`CU.step_h);
        if (`CU.idle && !prev_idle) begin
            $write("BOX %0d %0d %0d %0d",`CU.steps,`CU.certified,`CU.cert_class,`CU.contract_err);
            for(int j=0;j<16;j++) $write(" %0d",`CU.U[j]);
            for(int i=0;i<10;i++) $write(" %0d %0d",$signed(`CU.accA[i]),$signed(`CU.accB[i]));
            $display("");
        end
    end
endmodule
"""


def build(work):
    core = "rtl/v1_zmmul_p/"
    files = [core+x+".sv" for x in ("fault_v_pkg", "a_stream_pkg")]
    files += [f[3:] for f in git("ls-tree", "-r", "--name-only", PIN, "v2/"+core).decode().splitlines()
              if f.endswith(".sv") and f[3:] not in files and not f.endswith("/fault_v_soc.sv")]
    files += ["rtl/"+x+".sv" for x in ("feed/fv2_dot_engine2", "state/fv2_ring_chk",
              "bounds/fv2_cert_unit", "state/fv2_seq", "soc/fv2_mem", "soc/fv2_mmio", "soc/fv2_soc")]
    files += ["model.v", "verify/soc/tb_soc.sv"]
    for f in files + ["tools/fv2c.py", "benchmarks/g10/fv2c_cert1.py", "verify/soc/run_soc.py",
                      "runtime/fw2/build.sh", "runtime/fw2/crt0.S", "runtime/fw2/link.ld", "runtime/fw2/fv2_main.c"]:
        data = git("show", PIN+":final/design/macros/model.v") if f == "model.v" else blob(f)
        path = work/f
        path.parent.mkdir(parents=True, exist_ok=True)
        if f.endswith("fv2_soc.sv"):  # Verilator 5.020, both ports explicitly driven
            data = data.replace(b"sin_valid = 1'b0,", b"sin_valid,").replace(b"sin_data = 32'd0,", b"sin_data,")
        if f.endswith("run_soc.py"):
            data = data.replace(b"from oracle import Oracle", b"").replace(
                b'"Ubuntu-D", "--"', b'"Ubuntu-D", "-u", "anton", "--exec"')
        if f.endswith("tb_soc.sv"):
            tb = data.decode().replace("strm []", "strm [65536]").replace("strm = new[ns];", "")
            tb = tb[:tb.index("fork : run")] + """
        while (hops_done < nh && !halted && cyc < maxc) @(negedge clk);
        if (halted || hops_done != nh) $fatal;
        """ + tb[tb.index('$display("END cycles'):]
            data = tb.replace("endmodule", OBSERVER).encode()
        path.write_bytes(data)
    args = ["verilator", "--binary", "--timing", "-j", "6", "-Wno-fatal", "--top-module", "tb_soc",
            "-GSEQ_CERT=1", "-GSEQ_CSCHEME=1", "-GCPU_REQ_REG=1", "-GCPU_REQ_DEC=1", *files]
    try:
        wsl(work, *args)
    except subprocess.CalledProcessError as e:
        print(e.stderr.decode(errors="replace")[-2500:])
        raise


def simulate(work, cfg, model, hop, stream, count):
    m = json.loads(model)
    (work/"model.json").write_bytes(model)
    flags = "-DSTAMP -DCERT_HEAD"
    x = np.load(stream).astype(np.int64)[:count*hop]
    if cfg == "B8":
        stride, receptive = 1, 1
        for layer in m["convs"]:
            receptive += stride*(layer["k"]-1)
            stride *= layer["s"]
        chunks = m["arch"]["window"]//stride + (receptive-1)//stride
        flags += f" -DB6_DENSE -DB6_NCH={chunks}"
        x = np.concatenate([x[max(0,end-chunks*stride):end] for end in range(hop,len(x)+1,hop)])
    subprocess.run([sys.executable, "-B", "verify/soc/run_soc.py", "cell", "model.json", str(hop),
                    str(stream), str(count), "--fw-flags="+flags, "--prepare-only=1",
                    "--tool="+str(work/"benchmarks/g10/fv2c_cert1.py")], cwd=work,
                   stdout=subprocess.DEVNULL, check=True)
    cell = work/"verify/soc/work_cell"
    words = x.astype("i1").view("<u4")
    np.savetxt(cell/"stream.hex", words, fmt="%08x")
    path = cell/"soc_args.txt"
    args = path.read_text().split()
    args[3] = "compiled/scratch.hex"
    args[5], args[7], args[8] = str(len(words)), str(len(m["fc2"]["bias"])+5), str(count*3000000)
    path.write_text(" ".join(args)+"\n")
    return wsl(cell, "../../../obj_dir/Vtb_soc")


def cells():
    order = json.loads(blob("benchmarks/g10/run_order.json"))["order"]
    return sorted((c,m,h,u) for c,m,h,u in order if c in ("B8","B9") and m.endswith("_flat"))


def source(key, unit):
    path = json.loads(blob("benchmarks/g10/registry.json"))["models"][key]
    model = blob(path)
    scale = json.loads(model)["input_scale"]
    return model, CACHE/f"{unit}_{scale:.12g}.npy"


def trace_length(hop, unit):
    # First registered unit per runnable cell plus a tied and a warm window.
    if unit == "pu_test_1" and hop == 64:
        return 18
    if hop < 1024 and int(unit.split("_")[-1]) == 0:
        return 4
    return 0


def capture(work, output):
    output.mkdir()
    build(work)
    for cfg, key, hop, unit in cells():
        if count := trace_length(hop, unit):
            name = f"{cfg}_{key}_{hop}_{unit}"
            print(name, flush=True)
            model, stream = source(key, unit)
            raw = simulate(work, cfg, model, hop, stream, count)
            (output/(name+".log")).write_bytes(raw)
