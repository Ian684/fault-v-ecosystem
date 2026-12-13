"""OS03 on 2.0: FaultOS's sequencer HAL (packages/fault-os/fault_os_seq.c) on the 2.0 RTL.

examples/v2-os-seq/main.c runs the pu3_flat model's hops as sequencer jobs owned by one FaultOS task, next to an
intruder task and a non-AI task, then exercises error/EPOCH recovery, stale tickets, drain, HAL cancel and a direct
hardware cancel (see the file header for the output protocol). The model image comes from the manifest's bound
fv2c; the firmware is linked with the bound fw2 crt0/link.ld (firmware region raised to FW_BYTES).

Pass: on two RTL boots the output words equal, word for word, the sequence built here independently: the hop
records from packages/fault-nn/stream_v2.py with the stream restarting at hop 2 (the firmware's EPOCH), the fixed
check markers (all checks passed), the non-AI checksum computed in Python, and the epoch number 1 after every
reset, and a hardware abort observed on the direct register cancel.
Controls: nine one-line HAL mutants (MUTANTS) must each change the output. Revised after the independent review
evidence/k5-os03-review-20261210 (M1 cancel/abort classification, M2 foreign EPOCH, M3 HAL abort judged, L1, L5). Usage: python tests/run_v2_os_seq.py --hardware ../Fault_V2_Diamond/fault-v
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
from run_v2_sdk import RTL_ORDER, RTL_TAIL  # noqa: E402
from run_v2_nn import IMEM_WORDS, DMEM_WORDS, SCRATCH_WORDS, MODELS, ONNX, bench, samples  # noqa: E402
from fv import CONTRACTS, read_json, verify_v2_targets  # noqa: E402
import native_onnx  # noqa: E402
from lower_v2 import lower  # noqa: E402
import stream_v2  # noqa: E402

MODEL, HOPS, EPOCH_HOP, FW_BYTES = "pu3_flat", 5, 2, 4096
HARDWARE = ["v2/tools/fv2c.py", "v2/runtime/fw2/crt0.S", "v2/runtime/fw2/link.ld"]
OS_SOURCES = ["packages/fault-os/fault_os.c", "packages/fault-os/fault_os_seq.c", "examples/v2-os-seq/main.c"]
# One-line HAL mutants (file, old, new). Each must change the firmware's output.
MUTANTS = {
    "owner not checked": ("fault_os_seq.c", "&& owner.slot == manager->owner.slot && owner.generation == manager->owner.generation",
                          ""),
    "ticket not checked": ("fault_os_seq.c", " && ticket == manager->generation", ""),
    "sticky error not enforced": ("fault_os_seq.c", "if (manager->faulted || (FV_SEQ_STAT(0) & FV_SEQ_ERROR))\n        return FV_OS_INVALID;",
                                  ""),
    "stale epoch not dropped": ("fault_os_seq.c", "if (status >> 16 != manager->job_epoch) {", "if (0) {"),
    "epoch not taken at submit": ("fault_os_seq.c", "manager->epoch = manager->job_epoch = FV_SEQ_STAT(0) >> 16;",
                                  "manager->job_epoch = manager->epoch;"),
    "single completion not enforced": ("fault_os_seq.c", "    *completion = manager->completion;\n    manager->state = FV_OS_SEQ_FREE;",
                                       "    *completion = manager->completion;"),
    "drain wakes a cancelled owner": ("fault_os_seq.c", "    if (!has_owner) {\n        manager->state = FV_OS_SEQ_FREE;\n        return FV_OS_OK;\n    }\n    manager->completion.status",
                                      "    manager->completion.status"),
    "cancel accepted for any job": ("fault_os_seq.c", "    if (!manager->job_cancellable)\n        return FV_OS_INVALID;", ""),
    "cancel not marked": ("fault_os_seq.c", "manager->completion.cancelled = manager->state == FV_OS_SEQ_DRAINING;",
                          "manager->completion.cancelled = 0;"),
}


def expected_words(ir, x, hop):
    reference = stream_v2.stream(ir, x, hop, epoch_at=EPOCH_HOP)
    def record(h):
        logits, best, _ = reference[h]
        return [0xF2000000 | h, *(v & 0xFFFFFFFF for v in logits), best]
    total = 0
    for i in range(1024):
        total = (total * 31 + (i ^ 0x5A)) & 0xFFFFFFFF
    words = [0xF5010001, *record(0), *record(1), 0xF5020000, 0xF5030000 | 1 << 8 | 2]
    for h in range(EPOCH_HOP, HOPS):
        words += record(h)
    return words + [0xF5040000, 0xF5070000, 0xF5050000, 0xF5E00001, 0xF5060000, 0xF5A00000 | (total & 0xFFFF), 0xF5FF0000], reference


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--hardware", required=True, type=Path)
    cli.add_argument("--wsl", default="Ubuntu-D")
    args = cli.parse_args()
    run_id = datetime.now(timezone.utc).strftime("k7-v2-os-seq-%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    evidence, scratch = ROOT / "evidence" / run_id, ROOT / ".tooling" / run_id
    evidence.mkdir()
    scratch.mkdir()
    report = {"run_id": run_id, "exit": 1, "evidence_level": "SIM", "target": "fv2-pynq-k4_75", "model": MODEL,
              "scope": "FaultOS sequencer HAL on 2.0 RTL: ownership, error/EPOCH, stale tickets, drain, cancel, "
                       "single completion, reset; hop records against stream_v2", "builds": {}}
    wsl = ["wsl", "-d", args.wsl]

    def linux(path):
        return execute([*wsl, "--", "wslpath", "-a", path.as_posix()], scratch, "wslpath").strip()

    try:
        verify_v2_targets(args.hardware)
        entry = next(item for item in read_json((CONTRACTS / "target.lock.json").read_bytes())["v2_targets"]
                     if item["id"] == "fv2-pynq-k4_75")
        manifest = read_json((CONTRACTS / entry["manifest"]).read_bytes())
        commit = entry["hardware_commit"]
        report.update(hardware_commit=commit, contract_sha256=entry["contract_sha256"], target_status=entry["status"])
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
        hop = MODELS[MODEL][0]
        onnx = ONNX / MODEL / "model.onnx"
        if sha(onnx.read_bytes()) != json.loads((ONNX / "receipt.json").read_text(encoding="utf-8"))["models"][MODEL]["onnx_sha256"]:
            raise ValueError("ONNX differs from its Scenario B receipt")
        ir = native_onnx.import_model(onnx)
        model = scratch / "model"
        model.mkdir()
        (model / "model.json").write_text(json.dumps(lower(ir)), encoding="ascii")
        execute([sys.executable, "-B", str(tools / "fv2c.py"), str(model / "model.json"), str(model), f"--hop={hop}",
                 f"--fw-bytes={FW_BYTES}"], model, "fv2c")
        x = samples(hop * HOPS, 0x0503)
        stream = [(x[i] & 255) | (x[i + 1] & 255) << 8 | (x[i + 2] & 255) << 16 | (x[i + 3] & 255) << 24
                  for i in range(0, len(x), 4)]
        expected, reference = expected_words(ir, x, hop)
        report["reference_sha256"] = sha(json.dumps(reference).encode())
        report["expected_words"] = len(expected)
        # The epoch must matter: without it hops >= 2 would differ (otherwise the restart is not observable).
        report["epoch_discriminates"] = any(a[:2] != b[:2] for a, b in zip(reference[EPOCH_HOP:],
                                                                         stream_v2.stream(ir, x, hop)[EPOCH_HOP:]))
        # RTL: manifest sources, board bench, two boots per firmware.
        rtl = scratch / "rtl"
        rtl.mkdir()
        paths = [name for name in manifest["bitstream_sources"] if name.endswith((".sv", ".v"))]
        if paths[:2] != RTL_ORDER or not set(RTL_TAIL) <= set(paths):
            raise ValueError("manifest bitstream sources lack the expected 2.0 SoC files")
        for name in paths:
            raw = hardware_blob(args.hardware, commit, name)
            if sha(raw) != manifest["bitstream_sources"][name]["git_blob_sha256"]:
                raise ValueError(f"RTL source not bound by the manifest: {name}")
            if name.endswith("/fv2_soc.sv"):
                raw = raw.replace(b"sin_valid = 1'b0", b"sin_valid").replace(b"sin_data = 32'd0", b"sin_data")
            (rtl / Path(name).name).write_bytes(raw)
        tb = hardware_blob(args.hardware, commit, "v2/verify/board/tb_board.sv").decode("ascii")
        text = bench(tb)
        hold = "            axr(8'h34, value);"
        if text.count(hold) != 1:
            raise ValueError("bench layout changed")
        # The firmware ends (main returns, crt0 EBREAK): keep polling after the last word until the core halts.
        text = text.replace(hold, "            for (int p = 0; p < 200000 && !status[0]; p++) axr(8'h04, status);\n" + hold)
        (rtl / "tb_board.sv").write_text(text, encoding="ascii")
        (rtl / "top.sv").write_text("module top; tb_board #(.CPU_REQ_REG(1),.CPU_REQ_DEC(1)) t(); endmodule\n",
                                    encoding="ascii")
        rtl_linux = linux(rtl)
        execute([*wsl, "--cd", rtl_linux, "--", "verilator", "--binary", "--timing", "-Wno-fatal", "-j", "4",
                 "--top-module", "top", *(Path(name).name for name in paths), "tb_board.sv", "top.sv"],
                rtl, "verilator-build", timeout=900)

        def build_and_run(label, patch=None):
            work = scratch / label.replace(" ", "_")
            work.mkdir()
            for name in OS_SOURCES:
                raw = (ROOT / name).read_text(encoding="utf-8")
                if patch and Path(name).name == patch[0]:
                    if raw.count(patch[1]) != 1:
                        raise ValueError(f"mutant {label} does not apply exactly once")
                    raw = raw.replace(patch[1], patch[2])
                (work / Path(name).name).write_text(raw, encoding="utf-8", newline="\n")
            shutil.copy(ROOT / "packages/fault-os/fault_os.h", work)
            shutil.copy(ROOT / "packages/fault-os/fault_os_seq.h", work)
            shutil.copy(model / "fv2_model.h", work)
            w = linux(work)
            t = linux(tools)
            execute([*wsl, "--cd", w, "--", "riscv64-unknown-elf-gcc", "-march=rv32i_zmmul", "-mabi=ilp32", "-O2",
                     f"-DFV_OS_SEQ_FW_BYTES={FW_BYTES}", "-Wall", "-Werror", "-ffreestanding", "-nostdlib",
                     "-nostartfiles", "-fno-builtin", "-I.",
                     "-T", f"{t}/link.ld", f"{t}/crt0.S", "main.c", "fault_os.c", "fault_os_seq.c", "-lgcc",
                     "-o", "fw.elf"], work, "gcc")
            for section, out in ((".text", "fw.imem.bin"), (".data", "fw.data.bin")):
                execute([*wsl, "--cd", w, "--", "riscv64-unknown-elf-objcopy", "-O", "binary", "-j", section,
                         "fw.elf", out], work, "objcopy")
            text = (work / "fw.imem.bin").read_bytes()
            text += b"\0" * (-len(text) % 4)
            imem = [int.from_bytes(text[i:i + 4], "little") for i in range(0, len(text), 4)]
            dmem = [int(v, 16) for v in (model / "dmem.hex").read_text(encoding="ascii").split()]
            data = (work / "fw.data.bin").read_bytes()
            data += b"\0" * (-len(data) % 4)
            base = DMEM_WORDS - FW_BYTES // 4
            for i in range(0, len(data), 4):
                if dmem[base + i // 4]:
                    raise ValueError("model image overlaps the firmware region")
                dmem[base + i // 4] = int.from_bytes(data[i:i + 4], "little")
            scr = [int(v, 16) for v in (model / "scratch.hex").read_text(encoding="ascii").split()]
            if len(imem) > IMEM_WORDS or (len(dmem), len(scr)) != (DMEM_WORDS, SCRATCH_WORDS):
                raise ValueError("images do not fit the 2.0 memory map")
            loads = ([(4 * i, v) for i, v in enumerate(imem + [0] * (IMEM_WORDS - len(imem)))]
                     + [(0x10000000 + 4 * i, v) for i, v in enumerate(dmem)]
                     + [(0x10010000 + 4 * i, v) for i, v in enumerate(scr)])
            (work / "load_addr.hex").write_text("".join(f"{a:08x}\n" for a, _ in loads), encoding="ascii", newline="\n")
            (work / "load_word.hex").write_text("".join(f"{v:08x}\n" for _, v in loads), encoding="ascii", newline="\n")
            (work / "stream.hex").write_text("".join(f"{v:08x}\n" for v in stream), encoding="ascii", newline="\n")
            output = execute([*wsl, "--cd", w, "--", f"{rtl_linux}/obj_dir/Vtop", f"+inputs={len(stream)}",
                              f"+results={len(expected)}"], work, "verilator-run", timeout=1800)
            boots = []
            for boot in range(2):
                words = [int(line.split()[4], 16) for line in output.splitlines()
                         if line.startswith(f"V2_OUT {boot} ")]
                status = next((line.split()[2] for line in output.splitlines() if line.startswith(f"V2_BOOT {boot} ")), None)
                info = words[len(expected) - 4] if len(words) == len(expected) else None
                matches = len(words) == len(expected) and all(e is None or e == w for e, w in zip(expected, words))
                first = next((i for i, (e, w) in enumerate(zip(expected, words)) if e is not None and e != w), None)
                boots.append({"words": len(words), "status": status, "equals_expected": matches,
                              "first_difference": first, "hardware_abort_info": None if info is None else f"{info:08x}",
                              "words_sha256": sha(b"".join(v.to_bytes(4, "little") for v in words))})
            for name in ("gcc.stdout", "gcc.stderr", "verilator-run.stdout", "verilator-run.stderr"):
                if (work / name).exists():
                    target = evidence / work.name / name
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes((work / name).read_bytes())
            return {"imem_words": len(imem), "fw_data_bytes": len(data), "load_sha256": sha(
                "".join(f"{a:08x} {v:08x}\n" for a, v in loads).encode()), "boots": boots}

        report["sources_sha256"] = {name: sha((ROOT / name).read_bytes()) for name in
                                    [*OS_SOURCES, "packages/fault-os/fault_os.h", "packages/fault-os/fault_os_seq.h",
                                     "tests/run_v2_os_seq.py"]}
        result = build_and_run("hal")
        report["builds"]["hal"] = result
        # Halted (bit 0) by the EBREAK after main (cause 9 in [23:16]), no loader error (bit 7).
        ok = report["epoch_discriminates"] and all(
            b["equals_expected"] and b["status"] and int(b["status"], 16) & 0x81 == 1
            and (int(b["status"], 16) >> 16) & 255 == 9 for b in result["boots"])
        for label, patch in MUTANTS.items():
            got = build_and_run("mutant " + label, patch)
            got["detected"] = not all(b["equals_expected"] for b in got["boots"])
            report["builds"]["mutant " + label] = got
            ok = ok and got["detected"]
        if not ok:
            raise ValueError("the HAL run or a control did not behave as required")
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
