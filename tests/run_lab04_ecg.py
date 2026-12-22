"""LAB04 pilot: do the frozen ECG models run on B3, B4 and B5, and what would a registered run cost?

ADR 0038 says a non-limited external-core comparison needs 30 independent units. The ECG domain of hardware ADR-0037
has them, but nobody has run B3-B5 on it. This development run answers what a registration must fix beforehand:
how many hops fit in the 16 KiB data memory, whether every class and logit is exact, how much stack is left, and how
long the registered run would take. It gives no gate credit.

Input is seeded noise and the PTB-XL tune fold (fold 9). Fold 10, the test fold, is never opened.
The firmware and testbench edits are those of run_lab04.py, imported unchanged. This file only adds the models, the
number of hops per cell and a stack monitor.

  wsl -d Ubuntu-D -u anton --cd /mnt/e/Codex/fault-v-ecosystem --exec python3 -B tests/run_lab04_ecg.py
  python -B tests/run_lab04_ecg.py --verify evidence/<run id>
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import io
import json
import os
from pathlib import Path
import runpy
import statistics
import subprocess
import sys
import tarfile
import tempfile
import time
from uuid import uuid4

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "tests"), str(ROOT / "packages/fault-lab")]
import int8_reference as ref  # noqa: E402
from lab04_checks import check, ports, reject, require  # noqa: E402
import run_lab04 as probe  # noqa: E402

DRIVE = Path("E:/Codex") if os.name == "nt" else Path("/mnt/e/Codex")
probe.HW = DRIVE / "Fault_V2_Diamond/fault-v"
ECG_COMMIT = "b52a28558424e7041dd082898687d89ae43bf611"   # G10b results, as pinned by the G10b audits
MODELS = {"ecg5_flat": "models/ptbxl/ecg5/model_flat_s1.json", "ecg5_gap": "models/ptbxl/ecg5/model_gap_s2.json"}
TUNE = DRIVE / "Fault_V2_Diamond/data/derived/g10b/tune"
TUNE_PIN = "evidence/runs/g10b_gate_20261220T143133Z_74b09b1/tune_manifest.json"
HOPS = (32, 64, 128, 256)
CELLS = [(m, h) for m in MODELS for h in HOPS]
CORES = {"B3": ["-march=rv32i_zmmul"], "B4": ["-march=rv32im"], "B5": ["-march=rv32im", "-DB5_XPULP"]}
RECORD = 5000            # samples in one 10 s ECG record
UNITS = 30
WARMUP = 3
JOBS = 4                 # the hardware sign-off shares this computer
RAM, RAM_END = 0x10000000, 0x10004000
# Data writes of each core, as the testbench sees them: (testbench, accepted write, address)
WRITES = {"B3": ("tb_fw.sv", "!rst && dut.ram_req_valid && dut.ram_req_ready && dut.b_req_write", "dut.b_req_addr"),
          "B4": ("tb_picorv32.v", "resetn && mem_valid && !mem_ready && |mem_wstrb", "mem_addr"),
          "B5": ("tb_cv32e40p.sv", "rst_n && data_req && data_we", "data_addr")}
SCRIPTS = [ROOT / p for p in ("tests/run_lab04_ecg.py", "tests/run_lab04.py", "tests/lab04_checks.py",
                              "packages/fault-lab/int8_reference.py")]


def model(name):
    return json.loads(probe.blob(MODELS[name], ECG_COMMIT))


def stream(kind, name, samples):
    if kind == "noise":
        return np.random.default_rng(20261222).integers(-128, 128, samples, dtype=np.int8)
    raw = (TUNE / f"{name}.npy").read_bytes()
    pin = json.loads(probe.blob(TUNE_PIN, ECG_COMMIT))["files"][name]
    require(probe.sha(raw) == pin, f"{name} tune stream differs from the hardware's gate manifest")
    return np.load(io.BytesIO(raw), allow_pickle=False)[:samples]


def expected(name, x, hop):
    """Class and logits of every hop from this project's own integer reference, recomputed over the whole prefix."""
    m = model(name)
    frames = ref.integer_layers(m, x[None])
    ends = range(hop - 1, len(x), hop)
    heads = [ref.integer_head(m, block) for block in ref.windows_at(m, frames, ends)]
    return [dict(logits=[int(v) for v in logits[0]], cls=int(cls[0])) for logits, cls, _ in heads]


def stage(work):
    probe.CELLS = []                      # stage RTL, firmware and testbenches only; the cells follow below
    probe.prepare(work)
    for core, (name, write, address) in WRITES.items():
        src = (work / name).read_text(encoding="utf8")
        if core == "B5":                  # stop after the last hop of this cell instead of hop 7
            src = probe.change(src, "32'hf4000007", "last_word")
        head, tail = src.rsplit("endmodule", 1)
        monitor = f"""
    logic [31:0] bss_end = 0, last_word = 0, low = 32'h{RAM_END:08x};
    initial if (!$value$plusargs("bss=%h", bss_end) || !$value$plusargs("last=%h", last_word)) $fatal(1, "plusargs");
    always @(posedge clk) if ({write} && {address} >= bss_end && {address} < 32'h{RAM_END:08x} && {address} < low)
        low <= {address};
    final $display("STACK %08x %08x", bss_end, low);
endmodule"""
        if core == "B5":                  # last_word is used above its declaration otherwise
            first = head.index(";", head.index("module tb_cv32e40p")) + 1
            head = head[:first] + "\n    logic [31:0] last_word = 0;" + head[first:]
            monitor = monitor.replace(", last_word = 0", "")
        (work / name).write_text(head + monitor + tail, encoding="utf8")


def link(work, folder, core, source, elf):
    """Compile one image. Returns None when it does not fit, and fails on any other error."""
    done = subprocess.run(["riscv64-unknown-elf-gcc", *CORES[core], "-mabi=ilp32", "-O2", "-Wall", "-Werror",
                           "-ffreestanding", "-nostdlib", "-nostartfiles", "-fno-builtin", "-DMODE_STREAM", "-DG10_LOGITS",
                           "-DPLAIN_C", f"-I{folder}", "-T", work / "link.ld", work / "crt0.S", work / "fw.c", source,
                           "-lgcc", "-o", elf], capture_output=True, text=True)
    if done.returncode == 0:
        return elf
    require("overflow" in done.stderr or "will not fit" in done.stderr, done.stderr[-800:])
    return None


def cell(work, gen, name, hop):
    """Find the largest number of hops that links on all three cores, and show that one more does not."""
    limit, sizes = RECORD // hop, {}

    def fits(count):
        folder = work / f"{name}_{hop}_{count}"
        folder.mkdir()
        (folder / "model.json").write_text(json.dumps(model(name)))
        np.save(folder / "x.npy", np.zeros(count * hop, np.int8))
        gen["main"](str(folder / "model.json"), str(folder / "x.npy"), count, hop,
                    str(folder / "model_fw.h"), str(folder / "x_stream.c"))
        gen["emit_b1"](model(name), folder / "model_b1.h")
        sizes[count] = {c: link(work, folder, c, folder / "x_stream.c", folder / f"{c}.elf") is not None for c in CORES}
        return sizes[count]["B3"]

    low, high = 0, limit
    while low < high:
        middle = (low + high + 1) // 2
        low, high = (middle, high) if fits(middle) else (low, middle - 1)
    require(low and all(sizes[low].values()), f"{name} hop {hop} does not fit")
    require(low == limit or not any(sizes[low + 1].values()), f"{name} hop {hop}: capacity differs between cores")
    return dict(model=name, hop=hop, hops=low, record_hops=limit)


def symbols(elf):
    rows = subprocess.run(["riscv64-unknown-elf-nm", elf], check=True, capture_output=True, text=True).stdout
    return {row.split()[-1]: int(row.split()[0], 16) for row in rows.splitlines() if len(row.split()) == 3}


def simulate(work, core, item, kind):
    name, hop, hops = item["model"], item["hop"], item["hops"]
    cell_dir = work / f"{name}_{hop}_{hops}"
    run = work / f"{core}_{name}_{hop}_{kind}"
    run.mkdir()
    x = stream(kind, name, hops * hop)
    (run / "x_stream.c").write_text("#include <stdint.h>\nconst int32_t X_LEN = %d;\nconst int8_t X_STREAM[%d] "
                                    "__attribute__((aligned(4))) = {%s};\n" % (len(x), len(x), ",".join(map(str, x))))
    elf = link(work, cell_dir, core, run / "x_stream.c", run / "fw.elf")
    require(elf, "image no longer fits")
    for section in ("text", "data"):
        subprocess.run(["riscv64-unknown-elf-objcopy", "-O", "binary", "-j", "." + section, elf, run / section], check=True)
        raw = (run / section).read_bytes()
        words = np.frombuffer(raw + bytes(-len(raw) % 4), "<u4")
        (run / f"{section}.hex").write_text("".join(f"{w:08x}\n" for w in words))
    names = symbols(elf)
    classes = len(model(name)["fc2"]["bias"])
    common = f"text.hex data.hex {hops * (classes + 1)} {(names['g_out'] - RAM) // 4}"
    lines = len((run / "text.hex").read_text().split())
    (run / "fw_args.txt").write_text(f"{common} {lines} 200000000\n")
    (run / "cv_args.txt").write_text(f"{common} 200000000\n")
    (run / "pico_args.txt").write_text(common + "\n")
    start = time.monotonic()
    done = subprocess.run(["nice", "-n", "15", work / core / "sim", f"+bss={names['__bss_end']:08x}",
                           f"+last={0xf4000000 | hops - 1:08x}"], cwd=run, capture_output=True, text=True, timeout=900)
    seconds = round(time.monotonic() - start, 2)
    keep = "\n".join(s for s in done.stdout.splitlines() if s.startswith(("PORT", "HALT", "STACK", "TIMEOUT", "DONE")))
    require(done.returncode == 0, f"{run.name}: {done.stdout[-400:]}{done.stderr[-400:]}")
    return f"{core}_{name}_{hop}_{kind}", dict(image_sha256=probe.sha(elf.read_bytes()), seconds=seconds), keep + "\n"


def audit(cells, runs, logs):
    """Compare every output with the reference and derive the numbers a registration needs."""
    refs = {(c["model"], c["hop"], k): expected(c["model"], stream(k, c["model"], c["hops"] * c["hop"]), c["hop"])
            for c in cells for k in ("noise", "tune")}
    rows = []
    for c in cells:
        for kind in ("noise", "tune"):
            want = refs[c["model"], c["hop"], kind]
            require(len(want) == c["hops"], "hop count")
            for core in CORES:
                key = f"{core}_{c['model']}_{c['hop']}_{kind}"
                log = logs[key]
                halt = {"B3": "cause=9", "B4": "trap=1", "B5": "done=1"}[core]
                require("HALT " + halt + " status=1 " in log and "TIMEOUT" not in log
                        and (core == "B3" or "bad_access=0" in log), key + " did not finish cleanly")
                events = ports(log)
                cycles = check(events, want)
                for index, field in ((0, 2), (1, 0), (2, 1), (2, 2), (len(want[0]["logits"]) + 2, 2)):
                    changed = [list(e) for e in events]
                    changed[index][field] ^= 1
                    reject(check, [tuple(e) for e in changed], want)
                reject(check, events[1:], want)
                bss_end, low = (int(v, 16) for v in log.split("STACK ")[1].split()[:2])
                require(bss_end < low < RAM_END and RAM_END - bss_end >= 1024, key + " stack reached the data")
                warm = cycles[WARMUP:]
                rows.append(dict(core=core, model=c["model"], hop=c["hop"], stream=kind, hops=len(cycles),
                                 warm_hops=len(warm), l2_median=statistics.median(warm), l2_min=min(warm),
                                 l2_max=max(warm), cold=cycles[:WARMUP], stack_bytes=RAM_END - low,
                                 stack_free_bytes=low - bss_end, cycles=int(log.split("cycles=")[1].split()[0]),
                                 seconds=runs[key]["seconds"]))
    total = {}
    for core in CORES:
        mine = [r for r in rows if r["core"] == core]
        rate = sum(r["cycles"] for r in mine) / sum(r["seconds"] for r in mine)
        cycles = UNITS * sum(r["cycles"] for r in mine if r["stream"] == "tune")
        total[core] = dict(cycles=cycles, cycles_per_second=round(rate), hours_one_process=round(cycles / rate / 3600, 2))
    return dict(cells=[dict(c, warm_hops=c["hops"] - WARMUP, meets_40_warm_hops=c["hops"] - WARMUP >= 40) for c in cells],
                runs=rows, exact_hops=sum(r["hops"] for r in rows), mismatches=0, mutations_rejected=6 * len(rows),
                registered_run_estimate=dict(units=UNITS, cores=total))


def pack(folder, logs):
    with tarfile.open(folder / "traces.tar.gz", "w:gz") as tar:
        for name in sorted(logs):
            info = tarfile.TarInfo(name + ".log")
            info.size = len(logs[name].encode())
            tar.addfile(info, io.BytesIO(logs[name].encode()))


def verify(folder):
    receipt = json.loads((folder / "receipt.json").read_bytes())
    require(receipt["run_id"] == folder.name and receipt["exit"] == 0 and receipt["gate_credit"] is False, "receipt")
    require(receipt["files"] == {p.name: probe.sha(p.read_bytes()) for p in folder.iterdir() if p.name != "receipt.json"},
            "file hashes")
    require(receipt["scripts"] == {p.name: probe.sha(p.read_bytes()) for p in SCRIPTS}, "script hashes")
    with tarfile.open(folder / "traces.tar.gz") as tar:
        logs = {m.name.removesuffix(".log"): tar.extractfile(m).read().decode() for m in tar}
    result = json.loads((folder / "audit.json").read_bytes())
    require(audit(receipt["cells"], receipt["runs"], logs) == result, "audit mismatch")
    print(f"Verified {len(logs)} runs and {result['exact_hops']} exact hops, {result['mutations_rejected']} mutations rejected.")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--verify", type=Path)
    args = parser.parse_args()
    if args.verify:
        return verify(args.verify)
    folder = ROOT / "evidence" / datetime.now(timezone.utc).strftime(f"lab04-ecg-pilot-%Y%m%dT%H%M%SZ-{uuid4().hex[:8]}")
    folder.mkdir()
    scripts = {p.name: probe.sha(p.read_bytes()) for p in SCRIPTS}
    receipt = dict(run_id=folder.name, exit=1, evidence_level="SIM", gate_credit=False, test_fold_opened=False,
                   hardware=dict(firmware=probe.FREEZE, models=ECG_COMMIT), external=probe.EXTERNAL,
                   models={m: probe.sha(probe.blob(p, ECG_COMMIT)) for m, p in MODELS.items()}, scripts=scripts)
    print(folder, flush=True)
    try:
        with tempfile.TemporaryDirectory(prefix="lab04-ecg-") as tmp, ThreadPoolExecutor(JOBS) as pool:
            work = Path(tmp)
            stage(work)
            build = subprocess.Popen(["nice", "-n", "15", "bash", ROOT / "tests/lab04_ecg_build.sh", work],
                                     stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
            gen = runpy.run_path(str(work / "gen.py"))
            quiet, sys.stdout = sys.stdout, open(os.devnull, "w")     # the generator prints one line per image
            try:
                cells = list(pool.map(lambda c: cell(work, gen, *c), CELLS))
            finally:
                sys.stdout = quiet
            print("hops that fit:", {f"{c['model']}@{c['hop']}": c["hops"] for c in cells}, flush=True)
            log = build.communicate()[0]
            (folder / "build.log").write_text(log, encoding="utf8")
            require(build.returncode == 0, "Verilator build failed:\n" + log[-1500:])
            jobs = sorted(((core, c, k) for core in CORES for c in cells for k in ("noise", "tune")),
                          key=lambda j: (j[0], -j[1]["hops"]))       # slowest first
            results = list(pool.map(lambda j: simulate(work, *j), jobs))
        logs = {name: text for name, _, text in results}
        pack(folder, logs)
        receipt.update(cells=cells, runs={name: info for name, info, _ in results})
        (folder / "audit.json").write_text(json.dumps(audit(cells, receipt["runs"], logs), indent=1), encoding="utf8")
        receipt["exit"] = 0
    finally:
        receipt["files"] = {p.name: probe.sha(p.read_bytes()) for p in folder.iterdir()}
        (folder / "receipt.json").write_text(json.dumps(receipt, indent=1), encoding="utf8")
    verify(folder)


if __name__ == "__main__":
    sys.exit(main())
