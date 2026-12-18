"""LAB04 post-freeze SIM diagnostic. No test dataset loader or hardware worktree reads."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import re
import runpy
import subprocess
import sys
import tempfile
import traceback
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
HW = Path("E:/Codex/Fault_V2_Diamond/fault-v")
FREEZE = "e2cd0debe5d5331e9da0c381e1e5ef90f566e9d1"
RESULT = "20e361e99f9f44355050eedb76a7a62f004b4a6c"
EXTERNAL = {"picorv32": "ef203c2b0a3fb793280f5114941416c425c5b461",
            "cv32e40p": "360d272898d81806be3377193870dbf83a3ea79f"}
CELLS = [(domain + "_" + head, hop) for domain, hops in
         (("pu3", (32, 64, 128, 256)), ("f9", (128,))) for head in ("flat", "gap") for hop in hops]
CORES = ("B3", "B4", "B5")
N = 8


def sha(data):
    return hashlib.sha256(data).hexdigest()


def git(repo, *args):
    return subprocess.check_output(["git", "-c", "safe.directory=" + repo.as_posix(),
                                    "-C", str(repo), *args])


def blob(path, commit=FREEZE):
    return git(HW, "show", commit + ":v2/" + path)


def export(repo, commit, path, dest):
    def copy(name):
        if name.endswith((".sv", ".svh", ".v", ".vh", ".flist")):
            out = dest / name
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(git(repo, "show", commit + ":" + name))


    with ThreadPoolExecutor(8) as pool:
        list(pool.map(copy, git(repo, "ls-tree", "-r", "--name-only", commit, path).decode().splitlines()))


def change(src, old, new):
    if src.count(old) != 1:
        raise ValueError(old)
    return src.replace(old, new)


def prepare(work):
    import numpy as np
    registry = json.loads(blob("benchmarks/g10/registry.json"))
    for name, pin in EXTERNAL.items():
        repo = HW.parent / "external" / name
        for path in (["picorv32.v"] if name == "picorv32" else
                     ["rtl", "bhv", "cv32e40p_manifest.flist"]):
            export(repo, pin, path, work)
    export(HW, FREEZE, "v2/rtl/v1_zmmul_p", work)
    (work / "model.v").write_bytes(git(HW, "show", FREEZE + ":final/design/macros/model.v"))
    (work / "fv2_perf.sv").write_bytes(blob("rtl/perf/fv2_perf.sv"))
    for name in ("crt0.S", "link.ld"):
        (work / name).write_bytes(blob("runtime/fw/" + name))
    gen = change(blob("runtime/fw/gen_fw.py").decode(), "first_end = W - 1 + hist", "first_end = hop - 1")
    (work / "gen.py").write_text(gen, encoding="utf8")
    helpers = runpy.run_path(str(work / "gen.py"))
    fw = blob("runtime/fw/fv2_fw_b1.c").decode()
    fw = change(fw, "g_out[w * (NCLS + 1)] = window(t_end);", """
        STATUS = 0xf3000000u | w;
        __asm__ volatile ("" ::: "memory");
        int best_class = window(t_end);
        STATUS = 0xf2000000u | w;
        for (int k = 0; k < NCLS; k++) STATUS = (uint32_t)g_z[k];
        STATUS = (uint32_t)best_class;
        STATUS = 0xf4000000u | w;
        g_out[w * (NCLS + 1)] = best_class;""")
    fw = change(fw, "STATUS = (uint32_t)(w + 2);", "")
    (work / "fw.c").write_text(fw, encoding="utf8")
    for tb, valid, word in [
        ("fw_v1/tb_fw.sv", "!rst && dut.ram_req_valid && dut.ram_req_ready && dut.b_req_write && dut.b_req_addr == 32'h20000000", "dut.b_req_wdata"),
        ("b4_picorv32/tb_picorv32.v", "resetn && mem_valid && !mem_ready && mem_wstrb == 15 && mem_addr == 32'h20000000", "mem_wdata"),
        ("b5_cv32e40p/tb_cv32e40p.sv", "rst_n && data_req && data_we && data_addr == 32'h20000000", "data_wdata")]:
        src = blob("verify/" + tb).decode()
        if tb.startswith("b"):
            src = src.replace("fork : run", "fork").replace("disable run;", "").replace("        join\n", "        join_any\n")
        if tb.startswith("b5"):
            # A logit or class can be 1. Only terminate after the final F4.
            src = change(src, "if (data_wdata == 1)", "if (data_wdata == 32'hf4000007)")
            src = change(src, "repeat (2) @(posedge clk)", "wait (status == 1)")
        src = re.sub(r"        fork\n(.*?)\n            begin repeat .*?\n        join_any", r"\1", src, flags=re.S)
        src = change(src, "endmodule", f"""
    initial begin repeat (200010000) @(posedge clk); $fatal(1, "TIMEOUT"); end
    always @(posedge clk) if ({valid})
        $display("PORT %0d %0d %08x", cycle, $time, {word});
endmodule""")
        (work / Path(tb).name).write_text(src, encoding="utf8")
    for model, hop in CELLS:
        d = work / f"{model}_{hop}"
        d.mkdir()
        (d / "model.json").write_bytes(blob(registry["models"][model]))
        np.save(d / "x.npy", samples(hop))
        helpers["main"](str(d / "model.json"), str(d / "x.npy"), N, hop, str(d / "model_fw.h"), str(d / "x_stream.c"))
        helpers["emit_b1"](json.loads((d / "model.json").read_bytes()), d / "model_b1.h")


def samples(hop):
    import numpy as np
    return np.random.default_rng(20261218).integers(-100, 101, N * hop, dtype=np.int8)


def simulate(folder):
    with tempfile.TemporaryDirectory(dir=ROOT) as tmp:
        work = Path(tmp)
        prepare(work)
        with (folder / "build.log").open("wb") as log:
            subprocess.run(["wsl", "-d", "Ubuntu-D", "-u", "anton", "--exec", "bash", "-lc",
                            f"bash tests/lab04.sh {work.name} {folder.relative_to(ROOT).as_posix()}"],
                           stdout=log, stderr=subprocess.STDOUT, check=True, timeout=7000, cwd=ROOT)


def audit(folder):
    from lab04_checks import frozen, traces
    reg = json.loads(blob("benchmarks/g10/registry.json"))
    raw = ROOT.parent / "fault-v-ecosystem/evidence/k5-g10-audit-20261212T062506Z-794d17ec/records.tar.gz"
    pairs = frozen(reg, json.loads(blob("benchmarks/g10/run_order.json")),
                   blob("evidence/g10/records.sha256", RESULT),
                   json.loads(blob("evidence/g10/summary.json", RESULT)), raw, CELLS, CORES)
    oracle = {}
    exec(compile(blob("reference/oracle.py"), "reference/oracle.py", "exec"), oracle)

    def reference(model, hop):
        o = oracle["Oracle"](json.loads(blob(reg["models"][model])))
        x = samples(hop).astype("int64")
        return [o.window(x[:end], end-1) for end in range(hop, len(x)+1, hop)]

    probe = traces(folder, CELLS, CORES, reference)
    return dict(frozen_descriptive_only=pairs, synthetic_stamped=probe,
                controls={"per_frozen_pair": ["median", "ci95", "n_ok", "limited"],
                          "per_probe": ["stamp", "cycle", "time", "logit", "class", "missing stamp"]})


SCRIPTS = [ROOT / "tests" / p for p in ("run_lab04.py", "lab04.sh", "lab04_checks.py")]


def verify(folder):
    from lab04_checks import require
    receipt = json.loads((folder / "receipt.json").read_bytes())
    require(receipt["run_id"] == folder.name and receipt["exit"] == 0 and
            receipt["freeze"] == FREEZE and receipt["results"] == RESULT and
            receipt["external"] == EXTERNAL and receipt["gate_credit"] is False, "receipt")
    require(receipt["files"] == {p.name: sha(p.read_bytes()) for p in folder.iterdir()
                                 if p.name != "receipt.json"}, "file hashes")
    require(receipt["scripts"] == {p.name: sha(p.read_bytes()) for p in SCRIPTS}, "script hashes")
    require(json.loads((folder / "audit.json").read_bytes()) == audit(folder), "audit mismatch")
    print("Verified 30 historical pairs, 30 synthetic traces and 300 rejected mutations.")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--verify", type=Path)
    args = parser.parse_args()
    if args.verify:
        verify(args.verify)
        return 0
    folder = ROOT / "evidence" / (datetime.now(timezone.utc).strftime("lab04-%Y%m%dT%H%M%SZ-") + uuid4().hex[:8])
    folder.mkdir(parents=True)
    print(folder, flush=True)
    scripts = {p.name: sha(p.read_bytes()) for p in SCRIPTS}
    rc = 1
    try:
        simulate(folder)
        (folder / "audit.json").write_text(json.dumps(audit(folder), indent=2), encoding="utf8")
        rc = 0
    except Exception:
        (folder / "failure.txt").write_text(traceback.format_exc(), encoding="utf8")
        traceback.print_exc()
    finally:
        receipt = dict(run_id=folder.name, exit=rc, evidence_level="SIM", freeze=FREEZE,
                       results=RESULT, external=EXTERNAL, gate_credit=False,
                       files={p.name: sha(p.read_bytes()) for p in folder.iterdir()},
                       scripts=scripts)
        (folder / "receipt.json").write_text(json.dumps(receipt, indent=2), encoding="utf8")
    return rc


if __name__ == "__main__":
    sys.exit(main())
