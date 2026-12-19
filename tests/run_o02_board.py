"""O02 on the board path of fv2-pynq-h2t-k4_62 (ADR 0043): the preemptive kernel through the PL wrapper's loader
and stream IO, on the target's RTL (the same image and protocol a board session runs).

packages/fault-os/h2t/preempt_board.S runs three never-yielding tasks under CLINT timer preemption (12 ticks,
round robin) and reports each tick (interrupted task, mepc, latency) and the results through the stream IO.

Oracle (independent of the kernel): the task results computed here; the tick records must name the tasks in round
robin order, every mepc must lie inside the interrupted task's code (symbols from the ELF), at least one tick must
interrupt a task inside its compute loop (its result is still correct afterwards, so its context survived) and at
least one must preempt a task spinning after it published (a task that never yields was preempted); the
latency word must be non-negative and below LATENCY_BOUND. Two boots per build.
Controls: -DCORRUPT (a register changed on every restore) and -DNO_ADVANCE (no round robin) must each fail.
Usage: python tests/run_o02_board.py --hardware ../Fault_V2_Diamond/fault-v
"""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import sys
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))
from run_rtl import execute, hardware_blob, sha  # noqa: E402
import v2_target  # noqa: E402
from run_v2_nn import IMEM_WORDS, DMEM_WORDS, SCRATCH_WORDS, bench  # noqa: E402

ASM = "packages/fault-os/h2t/preempt_board.S"
TASKS = ("sum", "squares", "hash")
TICKS, LATENCY_BOUND = 12, 512
CONTROLS = {"corrupt": "-DCORRUPT", "no advance": "-DNO_ADVANCE"}


def reference(n=180):
    h = 0
    for i in range(n, 0, -1):
        h = ((33 * h) ^ i) & 0xFFFFFFFF
    return [n * (n + 1) // 2, n * (n + 1) * (2 * n + 1) // 6, h]


def judge(words, symbols):
    if len(words) != 3 * TICKS + 4:
        return {"ok": False, "reason": f"{len(words)} words"}
    ticks, mid_loop, spinning = [], 0, 0
    for n in range(1, TICKS + 1):
        head, mepc, latency = words[3 * (n - 1):3 * n]
        task = head & 0xFF
        if head >> 8 != (0xF6000000 | n << 8) >> 8 or task != (n - 1) % 3:
            return {"ok": False, "reason": f"tick {n}: header {head:08x}"}
        name = TASKS[task]
        end = symbols[TASKS[task + 1]] if task < 2 else symbols["task_end"]
        if not symbols[name] <= mepc < end:
            return {"ok": False, "reason": f"tick {n}: mepc {mepc:08x} outside {name}"}
        if latency >= 1 << 31 or latency >= LATENCY_BOUND:
            return {"ok": False, "reason": f"tick {n}: latency {latency:08x}"}
        mid_loop += mepc < symbols[name + "_spin"]
        spinning += mepc >= symbols[name + "_spin"]
        ticks.append({"task": name, "mepc": f"{mepc:08x}", "latency": latency})
    results, end = words[3 * TICKS:3 * TICKS + 3], words[-1]
    ok = results == reference() and end == 0xF6FF0000 | TICKS and mid_loop > 0 and spinning > 0
    return {"ok": ok, "ticks": ticks, "results": results, "reference": reference(),
            "interrupted_mid_loop": mid_loop, "preempted_while_spinning": spinning}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--hardware", required=True, type=Path)
    cli.add_argument("--wsl", default="Ubuntu-D")
    args = cli.parse_args()
    target = v2_target.SECOND
    run_id = datetime.now(timezone.utc).strftime("o02-board-path-%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    evidence, scratch = ROOT / "evidence" / run_id, ROOT / ".tooling" / run_id
    evidence.mkdir()
    scratch.mkdir()
    report = {"run_id": run_id, "exit": 1, "evidence_level": "SIM", "target": target,
              "scope": "O02 preemptive kernel through the fv2-pynq-h2t-k4_62 PL wrapper loader and stream IO (RTL)",
              "builds": {}}
    wsl = ["wsl", "-d", args.wsl]

    def linux(path):
        return execute([*wsl, "--", "wslpath", "-a", path.as_posix()], scratch, "wslpath").strip()

    try:
        entry, manifest, status, inherited = v2_target.load(target, args.hardware)
        commit = entry["hardware_commit"]
        report.update(hardware_commit=commit, contract_sha256=entry["contract_sha256"], target_status=status["status"],
                      inherited_from_default=inherited)
        rtl = scratch / "rtl"
        rtl.mkdir()
        paths = v2_target.rtl_paths(manifest, target)
        for name in paths:
            raw = hardware_blob(args.hardware, commit, name)
            if sha(raw) != manifest["bitstream_sources"][name]["git_blob_sha256"]:
                raise ValueError(f"RTL source not bound by the manifest: {name}")
            patched = v2_target.verilator_patch(name, raw, target)
            if patched != raw:
                report.setdefault("verilator_staged_sha256", {})[name] = sha(patched)
            (rtl / Path(name).name).write_bytes(patched)
        tb = hardware_blob(args.hardware, commit, "v2/verify/board/tb_board.sv").decode("ascii")
        text = bench(tb)
        hold = "            axr(8'h34, value);"
        if text.count(hold) != 1:
            raise ValueError("bench layout changed")
        text = text.replace(hold, "            for (int p = 0; p < 200000 && !status[0]; p++) axr(8'h04, status);\n" + hold)
        (rtl / "tb_board.sv").write_text(text, encoding="ascii")
        (rtl / "top.sv").write_text("module top; tb_board #(.CPU_REQ_REG(1),.CPU_REQ_DEC(1)) t(); endmodule\n",
                                    encoding="ascii")
        rtl_linux = linux(rtl)
        execute([*wsl, "--cd", rtl_linux, "--", "verilator", "--binary", "--timing", "-Wno-fatal", "-j", "4",
                 "--top-module", "top", *(Path(name).name for name in paths), "tb_board.sv", "top.sv"],
                rtl, "verilator-build", timeout=900)
        report["sources_sha256"] = {p: sha((ROOT / p).read_bytes()) for p in (ASM, "tests/run_o02_board.py")}

        def build_and_run(label, flag=None):
            work = scratch / label.replace(" ", "_")
            work.mkdir()
            (work / "preempt_board.S").write_bytes((ROOT / ASM).read_bytes().replace(b"\r\n", b"\n"))
            w = linux(work)
            execute([*wsl, "--cd", w, "--", "riscv64-unknown-elf-gcc", "-march=rv32im_zicsr", "-mabi=ilp32",
                     "-nostdlib", "-nostartfiles", "-static", "-Wl,--no-relax,-Ttext=0,-Tdata=0x10000000",
                     *([flag] if flag else []), "-o", "k.elf", "preempt_board.S"], work, "gcc")
            for section, out in ((".text", "code.bin"), (".data", "data.bin")):
                execute([*wsl, "--cd", w, "--", "riscv64-unknown-elf-objcopy", "-O", "binary", "-j", section,
                         "k.elf", out], work, "objcopy")
            nm = execute([*wsl, "--cd", w, "--", "riscv64-unknown-elf-nm", "k.elf"], work, "nm")
            symbols = {parts[2]: int(parts[0], 16) for parts in (line.split() for line in nm.splitlines())
                       if len(parts) == 3}
            words = []
            for name in ("code.bin", "data.bin"):
                raw = (work / name).read_bytes()
                raw += b"\0" * (-len(raw) % 4)
                words.append([int.from_bytes(raw[i:i + 4], "little") for i in range(0, len(raw), 4)])
            imem, data = words
            if len(imem) > IMEM_WORDS or len(data) > DMEM_WORDS:
                raise ValueError("kernel does not fit")
            loads = ([(4 * i, v) for i, v in enumerate(imem + [0] * (IMEM_WORDS - len(imem)))]
                     + [(0x10000000 + 4 * i, v) for i, v in enumerate(data + [0] * (DMEM_WORDS - len(data)))]
                     + [(0x10010000 + 4 * i, 0) for i in range(SCRATCH_WORDS)])
            (work / "load_addr.hex").write_text("".join(f"{a:08x}\n" for a, _ in loads), encoding="ascii", newline="\n")
            (work / "load_word.hex").write_text("".join(f"{v:08x}\n" for _, v in loads), encoding="ascii", newline="\n")
            (work / "stream.hex").write_text("00000000\n", encoding="ascii", newline="\n")
            output = execute([*wsl, "--cd", w, "--", f"{rtl_linux}/obj_dir/Vtop", "+inputs=0",
                              f"+results={3 * TICKS + 4}"], work, "verilator-run", timeout=1800)
            boots = []
            for boot in range(2):
                got_words = [int(line.split()[4], 16) for line in output.splitlines()
                             if line.startswith(f"V2_OUT {boot} ")]
                state = next((line.split()[2] for line in output.splitlines() if line.startswith(f"V2_BOOT {boot} ")), None)
                got = judge(got_words, symbols)
                got["status"] = state
                got["halted_cleanly"] = bool(state) and int(state, 16) & 0x81 == 1 and (int(state, 16) >> 16) & 255 == 9
                got["ok"] = got["ok"] and got["halted_cleanly"]
                got["words_sha256"] = sha(b"".join(v.to_bytes(4, "little") for v in got_words))
                boots.append(got)
            names = ["gcc.stderr", "verilator-run.stdout", "verilator-run.stderr"]
            if flag is None:
                names += ["load_addr.hex", "load_word.hex", "stream.hex", "k.elf"]
            for name in names:
                if (work / name).exists():
                    out = evidence / work.name / name
                    out.parent.mkdir(parents=True, exist_ok=True)
                    out.write_bytes((work / name).read_bytes())
            return {"flag": flag, "symbols": {k: f"{v:08x}" for k, v in symbols.items()
                                              if k in (*TASKS, *(t + "_spin" for t in TASKS), "task_end")},
                    "imem_words": len(imem), "data_words": len(data),
                    "load_sha256": sha("".join(f"{a:08x} {v:08x}\n" for a, v in loads).encode()), "boots": boots}

        normal = build_and_run("kernel")
        report["builds"]["kernel"] = normal
        ok = all(b["ok"] for b in normal["boots"])
        if not ok:
            raise ValueError("the kernel build did not behave as required")
        for label, flag in CONTROLS.items():
            got = build_and_run("control " + label, flag)
            got["detected"] = not all(b["ok"] for b in got["boots"])
            report["builds"]["control " + label] = got
            ok = ok and got["detected"]
        if not ok:
            raise ValueError("a control was not detected")
        report["exit"] = 0
    except (OSError, ValueError, KeyError, StopIteration, subprocess.SubprocessError, RuntimeError) as error:
        report["error"] = str(error)
    report["files_sha256"] = {p.relative_to(evidence).as_posix(): sha(p.read_bytes())
                              for p in sorted(evidence.rglob("*")) if p.is_file()}
    (evidence / "receipt.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(run_id, report["exit"], report.get("error", ""))
    return report["exit"]


if __name__ == "__main__":
    raise SystemExit(main())
