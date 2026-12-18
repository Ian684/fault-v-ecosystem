"""O02 standalone H2T-1 SIM. Run from Windows with Ubuntu-D available."""
import gzip
import hashlib
import json
import subprocess
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
HW = "E:/Codex/Fault_V2_Diamond/fault-v"
PIN = "90032da62ddfd2491d4ccefc83ad03ab84bd78ea"
ASM = "packages/fault-os/h2t1/preempt.S"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def hardware(*args):
    return subprocess.check_output(["git", "-c", "safe.directory=" + HW, "-C", HW, *args])


def extract(work, meta):
    # run_soc.rtl_files, run.sources('h2t') and suites.build with tb_core.
    z = "v2/rtl/v1_zmmul_p/"
    names = hardware("ls-tree", "--name-only", PIN + ":" + z.rstrip("/")).decode().splitlines()
    first = ["fault_v_pkg.sv", "a_stream_pkg.sv"]
    files = [z + n for n in first] + ["v2/rtl/h2t/h2t_" + n + ".sv" for n in ("csr", "clint")]
    files += [z + n for n in sorted(names) if n.endswith(".sv") and n not in first + ["fault_v_soc.sv"]]
    files += ["v2/rtl/" + n + ".sv" for n in (
        "feed/fv2_dot_engine2", "state/fv2_ring_chk", "bounds/fv2_cert_unit",
        "state/fv2_seq", "soc/fv2_mem", "soc/fv2_mmio", "soc/fv2_soc")]
    files += ["final/design/macros/model.v", "v2/verify/h2t/tb_core.sv"]
    paths = []
    meta["hardware_sha256"] = {}
    for path in files:
        name = Path(path).name
        if name in ("control_fsm.sv", "fault_v_cpu.sv", "fv2_seq.sv", "fv2_mmio.sv", "fv2_soc.sv"):
            path = "v2/rtl/h2t/" + name
        data = hardware("show", PIN + ":" + path)
        meta["hardware_sha256"][path] = sha(data)
        if name == "fv2_soc.sv":
            # suites.py compatibility edit. tb_core already drives both to zero.
            data = data.replace(b"sin_valid = 1'b0,", b"sin_valid,").replace(b"sin_data = 32'd0,", b"sin_data,")
            meta["compiled_soc_sha256"] = sha(data)
        (work / name).write_bytes(data)
        paths.append(name)
    return paths


def run():
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out = ROOT / "evidence" / f"o02-h2t1-{stamp}-{uuid4().hex[:8]}"
    out.mkdir(parents=True)
    print(out, flush=True)
    meta = dict(run_id=out.name, upstream_commit=PIN, evidence_level="SIM", target="H2T-1 non-board", exit=1)
    try:
        with tempfile.TemporaryDirectory(dir=ROOT) as tmp:
            work = Path(tmp)
            sources = extract(work, meta)
            meta["software_sha256"] = {}
            for path in (ASM, "tests/o02.sh", "tests/run_o02.py"):
                data = (ROOT / path).read_bytes().replace(b"\r\n", b"\n")
                meta["software_sha256"][path] = sha(data)
                (work / Path(path).name).write_bytes(data)
            cmd = ["wsl", "-d", "Ubuntu-D", "-u", "anton", "--exec", "bash", "o02.sh", *sources]
            meta["command"] = cmd
            with (out / "build.txt").open("wb") as log:
                result = subprocess.run(cmd, cwd=work, stdout=log, stderr=subprocess.STDOUT)
            for p in work.iterdir():
                if p.suffix in (".log", ".trace", ".disasm", ".txt"):
                    (out / (p.name + ".gz")).write_bytes(gzip.compress(p.read_bytes(), mtime=0))
            result.check_returncode()
            meta["checks"] = audit(out)
            meta["exit"] = 0
    finally:
        meta["sha256"] = {p.name: sha(p.read_bytes()) for p in sorted(out.iterdir())}
        (out / "receipt.json").write_text(json.dumps(meta, indent=2) + "\n")

PERIOD = 3072
BASE = 0x10000000
CMP = 0x02004000
TASKS = ("sum", "squares", "hash")


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def reference(n=180):
    h = 0
    for i in range(n, 0, -1):
        h = ((33 * h) ^ i) & 0xffffffff
    return [n * (n + 1) // 2, n * (n + 1) * (2*n + 1) // 6, h]


def parse(trace, log):
    events = [s.split() for s in log.splitlines() if s.startswith("EVENT ")]
    lines = trace.splitlines()
    require(len(events) == len(lines) > 0, "event count")
    previous = -1
    for i, (line, event) in enumerate(zip(lines, events)):
        fields = line.split()
        require(len(fields) == 19 and len(event) == 6, "trace shape")
        row = [int(x, 10 if j in (0, 4) else 16) for j, x in enumerate(fields[:-1])]
        require(row[0] == int(event[1]) == i and row[3] == 3 and 0 <= row[4] < 32, "order/mode/rd")
        now = int(event[5], 16)
        require(previous < now == int(event[2]) == int(event[3], 16), "mtime")
        previous = now
        yield now, row, fields[-1]


def check(trace, log, disasm):
    import re
    symbols = {name: int(addr, 16) for addr, name in re.findall(r"^(\w+) <(\w+)>:", disasm, re.M)}
    starts = [symbols[name] for name in TASKS]
    ends = starts[1:] + [max(int(a, 16) for a in re.findall(r"^\s*([0-9a-f]+):", disasm, re.M)) + 4]
    regs = [0] * 32
    frames = {}
    results = [None] * 3
    slices = []
    active = None
    deadline = None
    ticks = 0
    pending_pc = None
    stores = {}
    halted = False
    for now, row, csr in parse(trace, log):
        _, pc, ins, _, rd, data, addr, _, mask, _, value, exc, cause, epc, _, irq, icause, mode = row
        require(not halted and now < 40000, "after halt or timeout")
        if pending_pc is not None:
            require(pc == pending_pc, "entry/resume PC")
            pending_pc = None
        if irq:
            require(active is not None and irq == 1 and not (exc or ins or mode or rd or mask)
                    and icause == 0x80000007 and pc == epc
                    and csr == f"341={pc:08x},342=80000007,343=00000000,300=00001880", "MTIP entry")
            require(deadline is not None and deadline <= now <= deadline + 16, "IRQ deadline")
            require(starts[active] <= pc < ends[active] and retired > 0, "interrupted task")
            frames[active] = [pc] + regs[1:]
            slices.append(dict(task=TASKS[active], deadline=deadline, mtime=now, pc=pc, retired=retired))
            pending_pc = symbols["trap"]
            active = deadline = None
            stores = {}
            continue
        if exc:
            require(active is None and ins == 0x00100073 and cause == 3 and mode == 1, "unexpected trap")
            halted = True
            continue
        if active is not None:
            require(starts[active] <= pc < ends[active] and ins & 127 != 0x73 and not mode, "task range/yield")
            retired += 1
        if rd:
            regs[rd] = data
        if mask:
            require(mask == 15, "partial write")
            if active is not None:
                require(addr == BASE + 388 + 4*active and results[active] is None, "result slot")
                results[active] = value
            elif addr == CMP:
                require(deadline is None and value == (len(slices)+1)*PERIOD and now < value, "mtimecmp")
                deadline = value
            elif addr == BASE + 384:
                require(value == ticks + 1 == len(slices), "tick counter")
                task = ticks % 3
                require(stores == {BASE + 128*task + 4*j: v for j, v in enumerate(frames[task])}, "saved frame")
                ticks += 1
            else:
                require(BASE <= addr < BASE + 384 and addr not in stores and ticks < len(slices), "unexpected store")
                stores[addr] = value
        if ins == 0x30200073:
            require(active is None and ticks == len(slices) < 12 and deadline is not None
                    and csr == "300=00001888", "mret")
            active = ticks % 3
            retired = 0
            pending_pc = starts[active]
            if active in frames:
                pending_pc, *expected = frames[active]
                for reg, want in enumerate(expected, 1):
                    require(regs[reg] == want, f"restore x{reg} task {active}")
    require(halted and ticks == 12 and deadline is None and log.count("HALT ") == 1
            and "\nHALT 9 " in log, "termination")
    require(results == reference(), f"results {results}")
    return dict(slices=slices, switches=len(slices)-1, results=results, reference=reference())


def read(out, name):
    return gzip.decompress((out / (name + ".gz")).read_bytes()).decode()


def inputs(out, name):
    log = read(out, "sim.log")
    require(log.count("COMPLETE") == 1 and log.count("BEGIN " + name + "\n") == 1, "simulation incomplete")
    segment = log.split("BEGIN " + name + "\n")[1].split("BEGIN ")[0]
    return read(out, name + ".trace"), segment, read(out, name + ".disasm")


def audit(out):
    normal = inputs(out, "normal")
    report = check(*normal)
    bad = normal[0].replace("02004000 0 f 00000000 00001800", "02004000 0 f 00000000 00000c00", 1)
    for args, reason in [(inputs(out, "corrupt"), "restore x27 task 0"), ((bad, *normal[1:]), "mtimecmp")]:
        try:
            check(*args)
        except ValueError as error:
            require(str(error) == reason, f"wrong control rejection: {error}")
            report.setdefault("rejected", []).append(reason)
        else:
            raise ValueError("accepted control " + reason)
    return report


if __name__ == "__main__":
    run()
