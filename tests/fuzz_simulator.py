"""More random programs for the two Spike comparisons of FaultSim.

run_spike.py (RV32I, the v1 core) and run_h2t_spike.py (RV32IM, CSRs, traps, user mode and PMP, the H2T core) compare
one fixed seed each and keep the whole trace as evidence. This run takes their program generators and comparisons as
they are, uses many other seeds, and keeps only counts: a seed reproduces its program, and the pinned Spike its trace.
Then it puts known faults into copies of the simulator; the run fails unless Spike exposes each of them.

  wsl -d Ubuntu-D -u anton --cd /mnt/e/Codex/fault-v-ecosystem --exec python3 -B tests/fuzz_simulator.py [--seed N]
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
SIMULATOR = ROOT / "packages/fault-sim"
SPIKE = ROOT / ".tooling/spike-build-lf/spike"
SPIKE_SHA256 = "629f3dda2c8782a91f9d78555b2ac58b91e0ecde92caa31ff5172ef2e1e0b1ab"      # the build of the H2T evidence
JOBS = 4
PREFIX = "riscv64-unknown-elf"
# Per ISA: -march, linker script and Spike options, as in the two scripts whose generators are used.
SETUP = {
    "rv32i": ("rv32i", "ENTRY(_start)\nPHDRS { code PT_LOAD FLAGS(5); }\nSECTIONS { .text 0x80000000 : { *(.text) } :code }\n",
              ["--isa=rv32i_zicsr", "--priv=m", "--instructions=105000", "-m16"]),
    "h2t": ("rv32im_zicsr", "ENTRY(_start)\nPHDRS { code PT_LOAD FLAGS(7); }\nSECTIONS { .text 0x80000000 : { *(.text) } :code\n"
            "  .tohost 0x8000c000 (NOLOAD) : { tohost = .; . += 8; fromhost = .; . += 8; } }\n",
            ["--isa=rv32im_zicsr_zicntr", "--priv=mu", "-l", "-m0x80000000:0x10000"]),
}
# Known faults: (ISA, name, file, exact text, replacement)
FAULTS = [
    ("rv32i", "SRA shifts in zeros", "core.py", "(signed(left, 32) if alternate else left) >> shift", "left >> shift"),
    ("rv32i", "SLT compares unsigned", "core.py", "int(signed(left, 32) < signed(right, 32))", "int(left < right)"),
    ("rv32i", "LH does not extend the sign", "core.py", "1: (2, True)", "1: (2, False)"),
    ("rv32i", "BGE taken only when greater", "core.py", "if holds != f3 & 1:", "if holds != f3 & 1 and (f3 != 5 or left != right):"),
    ("rv32i", "JALR keeps bit 0", "core.py", "((left + immediate) & MASK) & ~1", "((left + immediate) & MASK)"),
    ("h2t", "MULHSU takes both operands signed", "core.py", "b = signed(right, 32) if op == 1 else right", "b = signed(right, 32)"),
    ("h2t", "REM takes the sign of the divisor", "h2t.py", "(-remainder if signed_left < 0 else remainder)",
     "(-remainder if signed_right < 0 else remainder)"),
    ("h2t", "a trap does not record the value", "h2t.py", "mcause=record.cause, mtval=tval & MASK", "mcause=record.cause, mtval=0"),
    ("h2t", "PMP does not protect user mode", "h2t.py", "return bool(self.cfg[index] & bit)", "return True"),
    ("h2t", "a write to minstret also counts itself", "h2t.py", "self.minstret = (self.minstret - 1) & MASK64", "pass"),
]


def one(isa, seed, root):
    """Compare one program in the current folder. `root` holds the simulator under test."""
    sys.path.insert(0, str(ROOT / "tests"))
    import run_h2t_spike
    import run_spike
    generator = run_spike if isa == "rv32i" else run_h2t_spike
    generator.ROOT = root
    march, script, options = SETUP[isa]
    words = generator.program(seed)
    Path("workload.S").write_text(".globl _start\n.text\n_start:\n" + "".join(f"    .word 0x{w:08x}\n" for w in words))
    Path("spike.ld").write_text(script)
    subprocess.run([f"{PREFIX}-gcc", f"-march={march}", "-mabi=ilp32", "-nostdlib", "-mno-relax", "-Wl,-T,spike.ld,--no-relax",
                    "workload.S", "-o", "workload.elf"], check=True)
    subprocess.run([f"{PREFIX}-objcopy", "-O", "binary", "-j", ".text", "workload.elf", "imem.bin"], check=True)
    if Path("imem.bin").read_bytes() != b"".join(w.to_bytes(4, "little") for w in words):
        raise ValueError("linked image differs from the generated program")
    subprocess.run([SPIKE, *options, "--log-commits", "--log=spike.trace", "workload.elf"], check=True, timeout=120)
    with open("spike.trace", encoding="ascii") as trace:
        if isa == "rv32i":
            count, detail = generator.compare(words, trace)
            return dict(retired=count, detail=detail)
        counts, causes = generator.compare(words, generator.parse(trace))
        return dict(retired=counts["retire"], traps=counts["trap"], user=counts["user_retire"], detail=causes)


def job(work, label, isa, seed, root=ROOT):
    """Run one comparison in its own process, so that a faulty simulator cannot reach another job."""
    folder = work / label
    folder.mkdir()
    done = subprocess.run([sys.executable, "-B", __file__, "--one", isa, str(seed), str(root)], cwd=folder,
                          capture_output=True, text=True, timeout=300)
    shutil.rmtree(folder)
    lines = (done.stdout if done.returncode == 0 else done.stderr).strip().splitlines()
    return done.returncode, (json.loads(lines[-1]) if done.returncode == 0 else lines[-1] if lines else "no output")


def fault_job(work, fault):
    isa, name, file, old, new = fault
    root = work / f"fault{FAULTS.index(fault)}"
    shutil.copytree(SIMULATOR, root / "packages/fault-sim", ignore=shutil.ignore_patterns("__pycache__"))
    target = root / "packages/fault-sim" / file
    text = target.read_text(encoding="utf-8")
    if text.count(old) != 1:
        raise ValueError(f"fault '{name}' no longer matches {file}")
    target.write_text(text.replace(old, new), encoding="utf-8")
    code, message = job(work, f"run{FAULTS.index(fault)}", isa, 1, root)
    # A comparison failure is a ValueError; anything else means the fault broke the test itself.
    return dict(fault=name, isa=isa, caught=code != 0 and message.startswith("ValueError"), how=str(message)[:200])


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--one", nargs=3, metavar=("ISA", "SEED", "ROOT"), help=argparse.SUPPRESS)
    parser.add_argument("--seed", type=int, default=20261222)
    parser.add_argument("--rv32i", type=int, default=24)
    parser.add_argument("--h2t", type=int, default=8)
    args = parser.parse_args()
    if args.one:
        print(json.dumps(one(args.one[0], int(args.one[1]), Path(args.one[2]))))
        return 0
    start = time.monotonic()
    folder = ROOT / "evidence" / datetime.now(timezone.utc).strftime(f"fuzz-simulator-%Y%m%dT%H%M%SZ-{uuid4().hex[:8]}")
    folder.mkdir()
    result = dict(run_id=folder.name, exit=1, seed=args.seed, evidence_level="SIM", spike_sha256=SPIKE_SHA256,
                  boundary="synchronous RV32I and H2T instruction semantics on RAM, limits as in run_spike.py and run_h2t_spike.py")
    jobs = [("rv32i", args.seed + i) for i in range(args.rv32i)] + [("h2t", args.seed + i) for i in range(args.h2t)]
    try:
        if sha256(SPIKE.read_bytes()).hexdigest() != SPIKE_SHA256:
            raise ValueError("Spike is not the pinned build")
        with tempfile.TemporaryDirectory(prefix="fuzz-sim-") as tmp, ThreadPoolExecutor(JOBS) as pool:
            work = Path(tmp)
            rows = list(pool.map(lambda j: job(work, f"{j[0]}_{j[1]}", *j), reversed(jobs)))[::-1]
            faults = list(pool.map(lambda f: fault_job(work, f), FAULTS))
        failures = [f"{isa} seed {seed}: {info}" for (isa, seed), (code, info) in zip(jobs, rows, strict=True) if code]
        failures += [f"fault not caught: {f['fault']}: {f['how']}" for f in faults if not f["caught"]]
        good = [(isa, info) for (isa, _), (code, info) in zip(jobs, rows, strict=True) if not code]
        result.update(programs={isa: sum(i == isa for i, _ in good) for isa in SETUP},
                      retired={isa: sum(info["retired"] for i, info in good if i == isa) for isa in SETUP},
                      traps=sum(info.get("traps", 0) for _, info in good), user_retired=sum(info.get("user", 0) for _, info in good),
                      faults=faults, failures=failures, seconds=round(time.monotonic() - start, 1), exit=int(bool(failures)))
        (folder / "programs.json").write_text(json.dumps([dict(isa=isa, seed=seed, result=info) for (isa, seed), (_, info) in
                                                          zip(jobs, rows, strict=True)], indent=0) + "\n")
    except Exception as error:
        result["error"] = f"{type(error).__name__}: {error}"
        raise
    finally:
        sources = [Path(__file__).resolve(), ROOT / "tests/run_spike.py", ROOT / "tests/run_h2t_spike.py", *SIMULATOR.glob("*.py")]
        result["software_sha256"] = {p.relative_to(ROOT).as_posix(): sha256(p.read_bytes()).hexdigest() for p in sorted(sources)}
        result["files_sha256"] = {p.name: sha256(p.read_bytes()).hexdigest() for p in folder.iterdir()}
        (folder / "receipt.json").write_text(json.dumps(result, indent=1) + "\n")
    print(json.dumps({k: v for k, v in result.items() if k not in ("software_sha256", "files_sha256")}, indent=1))
    return result["exit"]


if __name__ == "__main__":
    sys.exit(main())
