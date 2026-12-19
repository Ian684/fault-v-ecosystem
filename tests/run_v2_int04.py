"""INT04 on 2.0 (ADR 0043): two AI models + one non-AI task under FaultOS on one sequencer, with H2T-4 context
save/restore, on the RTL of the staged second target fv2-pynq-h2t-k4_62.

examples/v2-int04/main.c runs kws10_gap (model A) and pu3_gap (model B) as two FaultOS tasks that share the
sequencer through packages/fault-os/fault_os_seq_ctx.c, next to a non-AI checksum task. Both models are compiled
by the manifest's bound fv2c into disjoint memory (packages/fault-cc/colink_v2.py). Model B injects a STALE error
and recovers with an EPOCH of its own rings.

Oracle (independent of the firmware and the RTL): packages/fault-nn/stream_v2.py per model, on its own input
samples; model A without restart, model B restarting at B_EPOCH_AT. The non-AI checksum is computed here.
Pass, on two RTL boots of each build:
  - "interleaved": every model's hop records equal its standalone reference, word for word; the records of the
    two models interleave in the output and the sequencer switched contexts; B's error was reported once, nobody
    could switch in before its recovery, and its EPOCH used B's ring mask; checksum and end marker as expected;
  - "solo" (A to completion, then B; same firmware, -DSOLO): the same per-model records;
  - each one-line mutant of the context layer (MUTANTS) changes the output or stops the run.
Usage: python tests/run_v2_int04.py --hardware ../Fault_V2_Diamond/fault-v [--target fv2-pynq-h2t-k4_62]
"""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import shutil
import subprocess
import sys
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "packages/fault-cc"))
sys.path.insert(0, str(ROOT / "packages/fault-nn"))
from run_rtl import execute, hardware_blob, sha  # noqa: E402
import v2_target  # noqa: E402
from run_v2_nn import IMEM_WORDS, DMEM_WORDS, SCRATCH_WORDS, MODELS, ONNX, bench, samples  # noqa: E402
import native_onnx  # noqa: E402
from lower_v2 import lower  # noqa: E402
import colink_v2  # noqa: E402
import stream_v2  # noqa: E402

MODEL_A, MODEL_B = "kws10_gap", "pu3_gap"
A_HOPS, B_HOPS, B_EPOCH_AT, B_PER_A, FW_BYTES, COUNTER_N = 6, 12, 5, 2, 4096, 4096
SEEDS = {MODEL_A: 0x0A04, MODEL_B: 0x0B04}
HARDWARE = ["v2/tools/fv2c.py", "v2/runtime/fw2/crt0.S", "v2/runtime/fw2/link.ld"]
OS_SOURCES = ["packages/fault-os/fault_os.c", "packages/fault-os/fault_os_seq.c", "packages/fault-os/fault_os_seq_ctx.c",
              "examples/v2-int04/main.c"]
HEADERS = ["packages/fault-os/fault_os.h", "packages/fault-os/fault_os_seq.h", "packages/fault-os/fault_os_seq_ctx.h"]
CTX = "fault_os_seq_ctx.c"
# One-line mutants of the context layer (file, old, new). Each must change the output or stop the run.
MUTANTS = {
    "image not saved on switch": (CTX, "    save(mux->loaded);\n    install", "    install"),
    "configuration not reinstalled": (CTX, "    install(mux->seq, ctx);\n    restore(ctx);", "    restore(ctx);"),
    "hi not restored": (CTX, "        FV_SEQ_CFG(0x80u + r) = ctx->hi[r];\n", ""),
    "slot_hi not restored": (CTX, "        FV_SEQ_CFG(0x88u + r) = ctx->slot_hi[r];\n", ""),
    "rd_lo not restored": (CTX, "        FV_SEQ_CFG(0x90u + r) = ctx->rd_lo[r];\n", ""),
    # (The idle check in bind is defensive only on this target: the CPU stalls on DMEM while the sequencer runs, so
    # no task executes during a job; removing it left the output unchanged, k8-v2-int04-20261219T145043Z-9bc5eda1.)
    "image saved into the next model slot": (CTX, "    save(mux->loaded);\n    install", "    save(ctx);\n    install"),
    "switch before recovery": (CTX, "    if (mux->seq->faulted || (FV_SEQ_STAT(0) & FV_SEQ_ERROR))\n        return FV_OS_INVALID;",
                               ""),
}


def turn_owner(k, solo):
    """examples/v2-int04/main.c turn_owner(): which model takes the next hop of input."""
    if solo:
        return 0 if k < A_HOPS else 1
    round_, pos = divmod(k, 1 + B_PER_A)
    return 1 if round_ >= A_HOPS else (0 if pos == 0 else 1)


def counter_sum():
    total = 0
    for i in range(COUNTER_N):
        total = (total * 31 + (i ^ 0x5A)) & 0xFFFFFFFF
    return total


def parse(words, ks):
    """Split the output into per-model hop records and the trailing markers; None if malformed."""
    if not words or words[0] != 0xF5010002:
        return None
    records, order, i = {0: [], 1: []}, [], 1
    while i < len(words) and words[i] >> 24 == 0xF2:
        m, hop = (words[i] >> 20) & 15, words[i] & 0xFFFFF
        if m not in ks or i + ks[m] + 2 > len(words):
            return None
        records[m].append([hop, *words[i + 1:i + 2 + ks[m]]])
        order.append(m)
        i += ks[m] + 2
    return {"records": records, "order": order, "markers": words[i:]}


def expectations(irs):
    """Everything the firmware's output is judged against, from the ONNX graphs and stream_v2 only."""
    hop_a, hop_b = MODELS[MODEL_A][0], MODELS[MODEL_B][0]
    xa, xb = samples(hop_a * A_HOPS, SEEDS[MODEL_A]), samples(hop_b * B_HOPS, SEEDS[MODEL_B])
    ref_a = stream_v2.stream(irs[MODEL_A], xa, hop_a)
    ref_b = stream_v2.stream(irs[MODEL_B], xb, hop_b, epoch_at=B_EPOCH_AT)
    ks = {0: len(irs[MODEL_A]["classes"]), 1: len(irs[MODEL_B]["classes"])}

    def stream_for(solo):
        per = {0: [xa[i:i + hop_a] for i in range(0, len(xa), hop_a)],
               1: [xb[i:i + hop_b] for i in range(0, len(xb), hop_b)]}
        taken, words = {0: 0, 1: 0}, []
        for k in range(A_HOPS + B_HOPS):
            m = turn_owner(k, solo)
            chunk = per[m][taken[m]]
            taken[m] += 1
            words += [(chunk[i] & 255) | (chunk[i + 1] & 255) << 8 | (chunk[i + 2] & 255) << 16
                      | (chunk[i + 3] & 255) << 24 for i in range(0, len(chunk), 4)]
        return words

    return {"ks": ks, "total": counter_sum(),
            "expected": {0: [[h, *(v & 0xFFFFFFFF for v in ref_a[h][0]), ref_a[h][1]] for h in range(A_HOPS)],
                         1: [[h, *(v & 0xFFFFFFFF for v in ref_b[h][0]), ref_b[h][1]] for h in range(B_HOPS)]},
            "epoch_discriminates": any(a[:2] != b[:2] for a, b in zip(
                ref_b[B_EPOCH_AT:], stream_v2.stream(irs[MODEL_B], xb, hop_b)[B_EPOCH_AT:])),
            "reference_sha256": sha(json.dumps([ref_a, ref_b]).encode()),
            "n_words": 1 + A_HOPS * (ks[0] + 2) + B_HOPS * (ks[1] + 2) + 4,
            "streams": {"interleaved": stream_for(False), "solo": stream_for(True)}}


def load_irs():
    receipt = json.loads((ONNX / "receipt.json").read_text(encoding="utf-8"))["models"]
    irs = {}
    for name in (MODEL_A, MODEL_B):
        onnx = ONNX / name / "model.onnx"
        if sha(onnx.read_bytes()) != receipt[name]["onnx_sha256"]:
            raise ValueError(f"{name}: ONNX differs from its Scenario B receipt")
        irs[name] = native_onnx.import_model(onnx)
    return irs


def judge(words, solo, exp):
    """One boot's output words against the expectations (also used by the board audit)."""
    if len(words) != exp["n_words"]:
        return {"parsed": False, "ok": False}
    parsed = parse(words, exp["ks"])
    if parsed is None:
        return {"parsed": False, "ok": False}
    markers, order = parsed["markers"], parsed["order"]
    switches = markers[1] & 0xFFFF if len(markers) == 4 and markers[1] >> 16 == 0xF5C0 else None
    interleaved = bool(order) and 0 in order and 1 in order and \
        order.index(1) < len(order) - 1 - order[::-1].index(0)
    got = {"parsed": True, "records_equal": parsed["records"] == exp["expected"],
           "error_report": f"{markers[0]:08x}" if markers else None,
           "switches": switches, "records_interleave": interleaved,
           "markers_ok": len(markers) == 4 and markers == [0xF5030100, markers[1],
                                                           0xF5A00000 | (exp["total"] & 0xFFFF), 0xF5FF0000]}
    # Solo: the context init leaves B loaded, so A binds once and B once (2 switches).
    got["ok"] = bool(got["records_equal"] and got["markers_ok"] and switches is not None
                     and (switches == 2 if solo else switches >= A_HOPS and interleaved))
    return got


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--hardware", required=True, type=Path)
    cli.add_argument("--wsl", default="Ubuntu-D")
    cli.add_argument("--target", default=v2_target.SECOND, choices=[v2_target.DEFAULT, v2_target.SECOND])
    args = cli.parse_args()
    run_id = datetime.now(timezone.utc).strftime("k8-v2-int04-%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    evidence, scratch = ROOT / "evidence" / run_id, ROOT / ".tooling" / run_id
    evidence.mkdir()
    scratch.mkdir()
    report = {"run_id": run_id, "exit": 1, "evidence_level": "SIM", "target": args.target,
              "models": {"A": MODEL_A, "B": MODEL_B}, "hops": {"A": A_HOPS, "B": B_HOPS}, "b_epoch_at": B_EPOCH_AT,
              "scope": "INT04 on 2.0 RTL: two AI models + one non-AI task under FaultOS sharing one sequencer with "
                       "H2T-4 context save/restore; per-model records vs the standalone stream_v2 reference, "
                       "interleaved and solo; model B error recovered with its own ring mask", "builds": {}}
    wsl = ["wsl", "-d", args.wsl]

    def linux(path):
        return execute([*wsl, "--", "wslpath", "-a", path.as_posix()], scratch, "wslpath").strip()

    try:
        if args.target != v2_target.SECOND:
            raise ValueError("REFUSED: the context layer needs the H2T-4 registers (fv2-pynq-h2t-k4_62 only); "
                             "on fv2-pynq-k4_75 the restore stores are no-ops")
        entry, manifest, status, inherited = v2_target.load(args.target, args.hardware)
        report["inherited_from_default"] = inherited
        commit = entry["hardware_commit"]
        report.update(hardware_commit=commit, contract_sha256=entry["contract_sha256"], target_status=status["status"])
        bound = {name: digest for group in manifest["bound_files"].values() for name, digest in group.items()}
        tools = scratch / "tools"
        tools.mkdir()
        for name in HARDWARE:
            raw = hardware_blob(args.hardware, commit, name)
            if bound.get(name) != sha(raw):
                raise ValueError(f"hardware file not bound by the manifest: {name}")
            (tools / Path(name).name).write_bytes(raw.replace(b"\r\n", b"\n"))
        (tools / "link.ld").write_text((tools / "link.ld").read_text(encoding="ascii").replace("2048", str(FW_BYTES)),
                                       encoding="ascii", newline="\n")
        irs = load_irs()
        compiled = [(name, lower(irs[name]), MODELS[name][0]) for name in (MODEL_A, MODEL_B)]
        fv2c = colink_v2.load_compiler(tools / "fv2c.py")
        results, dmem, scr, placement = colink_v2.compile_many(fv2c, compiled, FW_BYTES)
        report["placement"] = placement
        model = scratch / "model"
        model.mkdir()
        for (info, text), header in zip(results, ("model_a.h", "model_b.h")):
            if info["C"] > 64:
                raise ValueError("the firmware's GAP head holds at most 64 channels")
            (model / header).write_text(text, encoding="ascii", newline="\n")
        report["headers_sha256"] = {h: sha((model / h).read_bytes()) for h in ("model_a.h", "model_b.h")}
        exp = expectations(irs)
        if exp["ks"] != {0: results[0][0]["K"], 1: results[1][0]["K"]}:
            raise ValueError("class counts differ between the compiler and the reference")
        report["epoch_discriminates"] = exp["epoch_discriminates"]
        report["reference_sha256"] = exp["reference_sha256"]
        n_words = exp["n_words"]

        # RTL: manifest sources, board bench, two boots per firmware.
        rtl = scratch / "rtl"
        rtl.mkdir()
        paths = v2_target.rtl_paths(manifest, args.target)
        for name in paths:
            raw = hardware_blob(args.hardware, commit, name)
            if sha(raw) != manifest["bitstream_sources"][name]["git_blob_sha256"]:
                raise ValueError(f"RTL source not bound by the manifest: {name}")
            patched = v2_target.verilator_patch(name, raw, args.target)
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

        def build_and_run(label, solo=False, patch=None):
            work = scratch / label.replace(" ", "_")
            work.mkdir()
            for name in OS_SOURCES:
                raw = (ROOT / name).read_text(encoding="utf-8")
                if patch and Path(name).name == patch[0]:
                    if raw.count(patch[1]) != 1:
                        raise ValueError(f"mutant {label} does not apply exactly once")
                    raw = raw.replace(patch[1], patch[2])
                (work / Path(name).name).write_text(raw, encoding="utf-8", newline="\n")
            for name in HEADERS:
                shutil.copy(ROOT / name, work)
            for header in ("model_a.h", "model_b.h"):
                shutil.copy(model / header, work)
            w, t = linux(work), linux(tools)
            flags = [f"-DA_HOPS={A_HOPS}", f"-DB_HOPS={B_HOPS}", f"-DB_EPOCH_AT={B_EPOCH_AT}"] + (["-DSOLO"] if solo else [])
            execute([*wsl, "--cd", w, "--", "riscv64-unknown-elf-gcc", "-march=rv32i_zmmul", "-mabi=ilp32", "-O2",
                     f"-DFV_OS_SEQ_FW_BYTES={FW_BYTES}", *flags, "-Wall", "-Werror", "-ffreestanding", "-nostdlib",
                     "-nostartfiles", "-fno-builtin", "-I.", "-T", f"{t}/link.ld", f"{t}/crt0.S", "main.c",
                     "fault_os.c", "fault_os_seq.c", "fault_os_seq_ctx.c", "-lgcc", "-o", "fw.elf"], work, "gcc")
            for section, out in ((".text", "fw.imem.bin"), (".data", "fw.data.bin")):
                execute([*wsl, "--cd", w, "--", "riscv64-unknown-elf-objcopy", "-O", "binary", "-j", section,
                         "fw.elf", out], work, "objcopy")
            code = (work / "fw.imem.bin").read_bytes()
            code += b"\0" * (-len(code) % 4)
            imem = [int.from_bytes(code[i:i + 4], "little") for i in range(0, len(code), 4)]
            image = list(dmem)
            data = (work / "fw.data.bin").read_bytes()
            data += b"\0" * (-len(data) % 4)
            base = DMEM_WORDS - FW_BYTES // 4
            for i in range(0, len(data), 4):
                if image[base + i // 4]:
                    raise ValueError("model image overlaps the firmware region")
                image[base + i // 4] = int.from_bytes(data[i:i + 4], "little")
            if len(imem) > IMEM_WORDS or (len(image), len(scr)) != (DMEM_WORDS, SCRATCH_WORDS):
                raise ValueError("images do not fit the 2.0 memory map")
            loads = ([(4 * i, v) for i, v in enumerate(imem + [0] * (IMEM_WORDS - len(imem)))]
                     + [(0x10000000 + 4 * i, v) for i, v in enumerate(image)]
                     + [(0x10010000 + 4 * i, v) for i, v in enumerate(scr)])
            stream = exp["streams"]["solo" if solo else "interleaved"]
            (work / "load_addr.hex").write_text("".join(f"{a:08x}\n" for a, _ in loads), encoding="ascii", newline="\n")
            (work / "load_word.hex").write_text("".join(f"{v:08x}\n" for _, v in loads), encoding="ascii", newline="\n")
            (work / "stream.hex").write_text("".join(f"{v:08x}\n" for v in stream), encoding="ascii", newline="\n")
            output = execute([*wsl, "--cd", w, "--", f"{rtl_linux}/obj_dir/Vtop", f"+inputs={len(stream)}",
                              f"+results={n_words}"], work, "verilator-run", timeout=3000)
            boots = []
            for boot in range(2):
                words = [int(line.split()[4], 16) for line in output.splitlines() if line.startswith(f"V2_OUT {boot} ")]
                state = next((line.split()[2] for line in output.splitlines() if line.startswith(f"V2_BOOT {boot} ")), None)
                got = judge(words, solo, exp) if len(words) == n_words else {"parsed": False, "ok": False}
                got.update(words=len(words), status=state,
                           words_sha256=sha(b"".join(v.to_bytes(4, "little") for v in words)))
                # Halted (bit 0) by the EBREAK after main (cause 9 in [23:16]), no loader error (bit 7).
                got["halted_cleanly"] = bool(state) and int(state, 16) & 0x81 == 1 and (int(state, 16) >> 16) & 255 == 9
                got["ok"] = got.get("ok", False) and got["halted_cleanly"]
                boots.append(got)
            names = ["gcc.stdout", "gcc.stderr", "verilator-run.stdout", "verilator-run.stderr"]
            if patch is None:
                names += ["load_addr.hex", "load_word.hex", "stream.hex", "fw.elf"]
            for name in names:
                if (work / name).exists():
                    target = evidence / work.name / name
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes((work / name).read_bytes())
            return {"solo": solo, "imem_words": len(imem), "fw_data_bytes": len(data), "input_words": len(stream),
                    "load_sha256": sha("".join(f"{a:08x} {v:08x}\n" for a, v in loads).encode()), "boots": boots}

        report["sources_sha256"] = {name: sha((ROOT / name).read_bytes()) for name in
                                    [*OS_SOURCES, *HEADERS, "packages/fault-cc/colink_v2.py", "tests/run_v2_int04.py"]}
        ok = report["epoch_discriminates"]
        for label, solo in (("interleaved", False), ("solo", True)):
            got = build_and_run(label, solo)
            report["builds"][label] = got
            ok = ok and all(b["ok"] for b in got["boots"])
            if not ok:
                raise ValueError(f"the {label} build did not behave as required")
        for label, patch in MUTANTS.items():
            got = build_and_run("mutant " + label, False, patch)
            got["detected"] = not all(b["ok"] for b in got["boots"])
            report["builds"]["mutant " + label] = got
            ok = ok and got["detected"]
        if not ok:
            raise ValueError("a build or a control did not behave as required")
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
