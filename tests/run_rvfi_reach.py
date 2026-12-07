"""Find independent bounded SAT witnesses for the archived G3 reachability probes."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
from pathlib import Path, PurePosixPath
import re
import subprocess
import sys
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fv import ROOT, hardware_blob, sha

sys.path.insert(0, str(ROOT / "packages/fault-lab"))
from audit_g3_rvfi import COMMIT, RVFI

RF_COMMIT = "c992aa61fdfe0846c5ed90324c596202a1c69b76"
SIGNALS = ("rvfi_valid", "rvfi_insn", "rvfi_rd_addr", "rvfi_pc_rdata", "rvfi_pc_wdata",
           "rvfi_mem_wmask", "rvfi_order")
NAMES = ("ADD", "ADDI", "LUI", "AUIPC", "BEQ", "JAL", "JALR", "LB", "LH", "LW", "LBU",
         "LHU", "SB", "SH", "SW", "MUL", "MULH", "MULHSU", "MULHU", "SRA", "three_retirements")
ENCODINGS = ((0x707F | 0xFE000000, 0x33), (0x707F, 0x13), (0x7F, 0x37),
             (0x7F, 0x17), (0x707F, 0x63), (0x7F, 0x6F), (0x707F, 0x67),
             *((0x707F, 0x03 | (f3 << 12)) for f3 in (0, 1, 2, 4, 5)),
             *((0x707F, 0x23 | (f3 << 12)) for f3 in range(3)),
             *((0xFE00707F, 0x02000033 | (f3 << 12)) for f3 in range(4)),
             (0xFE00707F, 0x40005033))


def matches(index, state):
    valid, insn, rd, pc, pc_next, mask, order = (state[signal] for signal in SIGNALS)
    if valid != 1:
        return False
    if index == 20:
        return order == 2
    opcode_mask, opcode = ENCODINGS[index]
    if insn & opcode_mask != opcode:
        return False
    if index == 4:
        return pc_next != ((pc + 4) & 0xFFFFFFFF)
    if index in (12, 13, 14):
        return mask != 0
    return rd != 0


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--hardware", type=Path, required=True)
    cli.add_argument("--riscv-formal", required=True, help="WSL path to pinned riscv-formal checkout")
    cli.add_argument("--distro", default="Ubuntu-D")
    cli.add_argument("--indices", nargs="+", type=int, choices=range(21), default=list(range(21)))
    args = cli.parse_args()
    wsl = ["wsl", "-d", args.distro, "--"]
    macro = subprocess.check_output(wsl + ["git", "-C", args.riscv_formal, "show",
                                           RF_COMMIT + ":checks/rvfi_macros.vh"], timeout=30)
    manifest = hardware_blob(args.hardware, COMMIT, RVFI + "/SHA256SUMS").decode()
    hashes = {str(PurePosixPath(name)): digest
              for digest, name in (line.split(" *", 1) for line in manifest.splitlines())}
    run = datetime.now(timezone.utc).strftime("k5-rvfi-reach-%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    folder = ROOT / "evidence" / run
    folder.mkdir()
    work = ROOT / ".tooling" / run
    work.mkdir(parents=True)
    sources = {"rvfi_macros.vh": sha(macro)}
    (work / "rvfi_macros.vh").write_bytes(macro)
    for name in ("reach.sv", "rvfi_wrapper.sv", "fv2_cpu_tap_flat.v"):
        blob = hardware_blob(args.hardware, COMMIT, RVFI + "/" + name)
        if sha(blob) != hashes[name]:
            raise ValueError(f"source digest mismatch: {name}")
        sources[name] = sha(blob)
        (work / name).write_bytes(blob)
    linux = subprocess.check_output(wsl + ["wslpath", "-a", work.as_posix()], text=True).strip()
    version = subprocess.check_output(wsl + ["yosys", "-V"], text=True).strip()

    def witness(index):
        base = f"reach-{index:02}"
        name = f"reach/reach_{index}.log"
        archived = hardware_blob(args.hardware, COMMIT, f"{RVFI}/{name}")
        if sha(archived) != hashes[name]:
            raise ValueError(f"archive digest mismatch: {name}")
        expected = int(re.search(rb"was asserted in frame (\d+)", archived)[1])
        wires = " ".join("-show \\w." + name for name in SIGNALS)
        script = ("read -formal -sv reach.sv rvfi_wrapper.sv fv2_cpu_tap_flat.v; "
                  f"chparam -set K {index} reach; prep -flatten -nordff -top reach; memory_map; opt; "
                  f"sat -seq {expected + 1} -prove-asserts -set-assumes {wires} -dump_vcd {base}.vcd")
        command = ["wsl", "-d", args.distro, "--cd", linux, "--", "timeout", "90", "yosys", "-Q", "-T", "-p", script]
        result = subprocess.run(command, capture_output=True, timeout=105)
        log = result.stdout.decode("utf-8", "replace")
        rows = {}
        for step, name, binary in re.findall(r"(?m)^\s*(\d+)\s+\\w\.(\w+)\s+[-\d]+\s+[-\da-f]+\s+([01]+)\s*$", log):
            rows.setdefault(int(step), {})[name] = int(binary, 2)
        hits = [{"step": step, **state} for step, state in rows.items()
                if step > 1 and set(state) == set(SIGNALS) and matches(index, state)]
        log_name = base + ".log"
        (folder / log_name).write_bytes(result.stdout + result.stderr)
        vcd = work / (base + ".vcd")
        if vcd.is_file():
            (folder / vcd.name).write_bytes(vcd.read_bytes())
        verified = (result.returncode == 0 and "model found: FAIL!" in log and bool(hits) and vcd.is_file())
        return {"probe": NAMES[index], "index": index, "archive_abc_frame": expected,
                "yosys_steps": expected + 1, "command": command, "exit": result.returncode,
                "verified": verified, "hits": hits}

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(witness, sorted(set(args.indices))))
    failed = [row["probe"] for row in results if not row["verified"]]
    receipt = {"run_id": run, "exit": int(bool(failed)), "source_commit": COMMIT,
               "riscv_formal": RF_COMMIT, "tool": version, "evidence_level": "FORMAL_REACHABILITY",
               "scope": "Fresh Yosys SAT witnesses; no instruction correctness or ABC witness replay",
               "source_sha256": sources, "results": results, "failed": failed,
               "files_sha256": {p.name: sha(p.read_bytes()) for p in sorted(folder.iterdir())}}
    (folder / "receipt.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(run, len(results) - len(failed), "of", len(results), "verified", failed, flush=True)
    return receipt["exit"]


if __name__ == "__main__":
    raise SystemExit(main())
