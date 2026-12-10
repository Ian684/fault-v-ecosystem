"""2.0 NN path: FaultCC models through the locked 2.0 compiler and firmware on the 2.0 RTL, against a reference.

Each model is the FaultCC native IR imported from the standard ONNX already in evidence (Scenario B). The IR is
lowered to the model format of the manifest's bound compiler (`v2/tools/fv2c.py`), compiled with it, linked with
the bound streaming firmware (`v2/runtime/fw2`), loaded into `fv2_board_impl` over AXI-Lite (IMEM, DMEM and
scratchpad, as the PS host does) and fed an int8 stream; the bench drains the per-hop records (0xF2000000|hop,
K logits, class) while the firmware runs. Every hop must equal `packages/fault-nn/stream_v2.py`, which is written
from the numeric contract and reads the IR, not the lowered file. The hardware repository's oracle is run on a
few hops as a cross-check of the lowering and of the reference; it is not the pass criterion. Two boots each.
"""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import sys
from uuid import uuid4

from run_rtl import ROOT, execute, hardware_blob, sha
from run_v2_sdk import RTL_ORDER, RTL_TAIL

sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "packages/fault-cc"))
sys.path.insert(0, str(ROOT / "packages/fault-nn"))
from fv import CONTRACTS, read_json, verify_v2_targets  # noqa: E402
import native_onnx  # noqa: E402
from lower_v2 import lower, variant  # noqa: E402
import stream_v2  # noqa: E402

ONNX = ROOT / "evidence/k8-scenario-b-onnx-20261207T123622Z-da4c8ddb"
MODELS = {"pu3_gap": (64, 40), "pu3_flat": (64, 40), "kws10_gap": (512, 20), "kws10_primary_flat": (512, 20)}
# (case, model, firmware variant, hops); variants are the bound firmware's own build flags (fv2_main.c header).
CASES = [(name, name, "state", hops) for name, (_, hops) in MODELS.items()] + [
    ("pu3_gap-fast_gap", "pu3_gap", "fast_gap", 40), ("kws10_gap-fast_gap", "kws10_gap", "fast_gap", 20),
    ("pu3_gap-epoch", "pu3_gap", "epoch", 40), ("kws10_primary_flat-epoch", "kws10_primary_flat", "epoch", 20),
    ("pu3_gap-dense", "pu3_gap", "dense", 12), ("pu3_flat-dense", "pu3_flat", "dense", 12),
    # Full-scale stimulus (3x, clipped to int8) so the engine's convolution outputs reach the 127 clamp.
    ("pu3_gap-full_scale", "pu3_gap", "full_scale", 40), ("pu3_flat-full_scale", "pu3_flat", "full_scale", 40)]
HARDWARE_FILES = ["v2/tools/fv2c.py", "v2/runtime/fw2/build.sh", "v2/runtime/fw2/crt0.S",
                  "v2/runtime/fw2/fv2_main.c", "v2/runtime/fw2/link.ld", "v2/reference/oracle.py"]
IMEM_WORDS, DMEM_WORDS, SCRATCH_WORDS = 4096, 4096, 1024
MAX_INPUTS, MAX_RESULTS = 16384, 4096


def samples(count, seed):
    state, out = seed, []
    for _ in range(count):
        state = (state * 1103515245 + 12345) & 0x7FFFFFFF
        out.append((state >> 16) % 121 - 60)
    return out


def bench(original):
    head = original[original.index("module tb_board"):original.index("    string fi,")].replace("32'hC02", "32'd4")
    return head + f"""
    localparam int LOADS = {IMEM_WORDS + DMEM_WORDS + SCRATCH_WORDS};
    logic [31:0] load_addr[LOADS], load_word[LOADS], input_words[{MAX_INPUTS}];
    logic [31:0] value, status, level, stamp, word;
    integer sent, got, inputs, results;
    initial begin
        if (!$value$plusargs("inputs=%d", inputs) || !$value$plusargs("results=%d", results)) $fatal(1, "plusargs");
        $readmemh("load_addr.hex", load_addr);
        $readmemh("load_word.hex", load_word);
        $readmemh("stream.hex", input_words);
        repeat (4) @(posedge clk);
        @(negedge clk); resetn = 1;
        axr(8'h3c, value); $display("V2_ID %08h", value);
        for (int boot = 0; boot < 2; boot++) begin
            axw(8'h00, 32'h2);
            for (int i = 0; i < LOADS; i++) begin
                axw(8'h08, load_addr[i]);
                axw(8'h0c, load_word[i]);
                do axr(8'h04, status); while (status[1]);
                if (status[7]) $fatal(1, "boot write rejected");
            end
            axw(8'h00, 32'h1);
            sent = 0; got = 0;
            for (int poll = 0; poll < 4000000 && got < results; poll++) begin
                if (sent < inputs) begin
                    axr(8'h14, level);
                    for (int b = 0; b < 64 && b < 512 - level && sent < inputs; b++) begin
                        axw(8'h10, input_words[sent]); sent++;
                    end
                end
                axr(8'h20, level);
                for (int i = 0; i < level && got < results; i++) begin
                    axr(8'h18, stamp); axr(8'h1c, word);
                    $display("V2_OUT %0d %0d %0d %08h", boot, got, stamp, word); got++;
                end
                axr(8'h04, status);
                if (status[0] || status[7]) break;
            end
            axr(8'h34, value);
            $display("V2_BOOT %0d %08h %0d %0d", boot, status, got, value);
        end
        $display("V2_DONE");
        $finish;
    end
    initial begin #40s; $fatal(1, "watchdog expired"); end
endmodule
"""


def saturated(ir, x):
    """Per conv layer, how many outputs reach the 127 clamp on this stimulus (coverage, not a pass criterion)."""
    series, counts = [[value] for value in x], []
    for layer in ir["convs"]:
        series = stream_v2.conv_layer(series, layer)
        counts.append(sum(value == 127 for frame in series for value in frame))
    return counts


def records(words, classes):
    hops, index = [], 0
    while index < len(words):
        if words[index] >> 24 != 0xF2 or index + classes + 2 > len(words):
            raise ValueError(f"unexpected record word {words[index]:08x} at {index}")
        logits = [value - (1 << 32) if value >> 31 else value for value in words[index + 1:index + 1 + classes]]
        hops.append((words[index] & 0xFFFFFF, logits, words[index + 1 + classes]))
        index += classes + 2
    return hops


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--hardware", required=True, type=Path)
    cli.add_argument("--wsl", default="Ubuntu-D")
    cli.add_argument("--cases", nargs="+", default=[case for case, *_ in CASES])
    cli.add_argument("--rtl-patch", type=Path, help="mutation study only: JSON {file, old, new} applied to staged RTL")
    args = cli.parse_args()
    run_id = datetime.now(timezone.utc).strftime("k7-v2-nn-%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    evidence, scratch = ROOT / "evidence" / run_id, ROOT / ".tooling" / run_id
    evidence.mkdir()
    scratch.mkdir()
    report = {"run_id": run_id, "exit": 1, "evidence_level": "SIM", "target": "fv2-pynq-k4_75",
              "scope": "FaultCC IR -> bound fv2c + fw2 -> 2.0 RTL via the board AXI loader; per-hop exact check",
              "models": {}}
    try:
        status = verify_v2_targets(args.hardware)["fv2-pynq-k4_75"]
        entry = next(item for item in read_json((CONTRACTS / "target.lock.json").read_bytes())["v2_targets"]
                     if item["id"] == "fv2-pynq-k4_75")
        manifest = read_json((CONTRACTS / entry["manifest"]).read_bytes())
        commit = entry["hardware_commit"]
        report.update(hardware_commit=commit, contract_sha256=entry["contract_sha256"], target_status=status["status"])
        bound = {name: digest for group in manifest["bound_files"].values() for name, digest in group.items()}
        tools = scratch / "hw"
        (tools / "fw2").mkdir(parents=True)
        staged = {}
        for name in HARDWARE_FILES:
            raw = hardware_blob(args.hardware, commit, name)
            if bound.get(name) != sha(raw):
                raise ValueError(f"hardware file not bound by the manifest: {name}")
            staged[name] = sha(raw)
            (tools / ("fw2" if "/fw2/" in name else "") / Path(name).name).write_bytes(raw.replace(b"\r\n", b"\n"))
        report["hardware_files_sha256"] = staged
        sys.path.insert(0, str(tools))
        import numpy as np
        from oracle import Oracle

        wsl = ["wsl", "-d", args.wsl]

        def linux_path(path):
            return execute([*wsl, "--", "wslpath", "-a", path.as_posix()], scratch, "wslpath").strip()

        patch = read_json(args.rtl_patch.read_bytes()) if args.rtl_patch else None
        if patch:
            report["evidence_level"] = "SIM_MUTANT"
        paths = [name for name in manifest["bitstream_sources"] if name.endswith((".sv", ".v"))]
        if paths[:2] != RTL_ORDER or not set(RTL_TAIL) <= set(paths):
            raise ValueError("manifest bitstream sources lack the expected 2.0 SoC files")
        rtl = scratch / "rtl"
        rtl.mkdir()
        for name in paths:
            raw = hardware_blob(args.hardware, commit, name)
            if sha(raw) != manifest["bitstream_sources"][name]["git_blob_sha256"]:
                raise ValueError(f"RTL source not bound by the manifest: {name}")
            if name.endswith("/fv2_soc.sv"):
                raw = raw.replace(b"sin_valid = 1'b0", b"sin_valid").replace(b"sin_data = 32'd0", b"sin_data")
            if patch and Path(name).name == patch["file"]:
                old, new = patch["old"].encode(), patch["new"].encode()
                if raw.count(old) != 1 or old == new:
                    raise ValueError(f"mutation does not apply exactly once to {name}")
                raw = raw.replace(old, new)
                report["rtl_patch"] = {**patch, "staged_sha256": sha(raw)}
            (rtl / Path(name).name).write_bytes(raw)
        tb = hardware_blob(args.hardware, commit, "v2/verify/board/tb_board.sv").decode("ascii")
        (rtl / "tb_board.sv").write_text(bench(tb), encoding="ascii")
        (rtl / "top.sv").write_text("module top; tb_board #(.CPU_REQ_REG(1),.CPU_REQ_DEC(1)) t(); endmodule\n",
                                    encoding="ascii")
        rtl_linux = linux_path(rtl)
        execute([*wsl, "--cd", rtl_linux, "--", "verilator", "--binary", "--timing", "-Wno-fatal", "-j", "4",
                 "--top-module", "top", *(Path(name).name for name in paths), "tb_board.sv", "top.sv"],
                rtl, "verilator-build", timeout=900)
        receipts = json.loads((ONNX / "receipt.json").read_text(encoding="utf-8"))
        failures = []
        for case, name, kind, hops in (item for item in CASES if item[0] in args.cases):
            hop = MODELS[name][0]
            work = scratch / case
            work.mkdir()
            onnx = ONNX / name / "model.onnx"
            if sha(onnx.read_bytes()) != receipts["models"][name]["onnx_sha256"]:
                raise ValueError(f"{name}: ONNX differs from its Scenario B receipt")
            ir = native_onnx.import_model(onnx)
            model = lower(ir)
            (work / "model.json").write_text(json.dumps(model), encoding="ascii")
            execute([sys.executable, "-B", str(tools / "fv2c.py"), str(work / "model.json"), str(work),
                     f"--hop={hop}"], work, "fv2c")
            flags, epoch_at, ranges = variant(ir, "state" if kind == "full_scale" else kind, hop, hops)
            plan = read_json((work / "manifest.json").read_bytes())
            work_linux = linux_path(work)
            execute([*wsl, "--", "bash", linux_path(tools / "fw2" / "build.sh"), work_linux, flags, "2048"],
                    work, "firmware")
            text = (work / "fw.imem.bin").read_bytes()
            text += b"\0" * (-len(text) % 4)
            imem = [int.from_bytes(text[i:i + 4], "little") for i in range(0, len(text), 4)]
            if len(imem) > IMEM_WORDS:
                raise ValueError(f"{name}: firmware exceeds IMEM")
            dmem = [int(line, 16) for line in (work / "dmem.hex").read_text(encoding="ascii").split()]
            data = (work / "fw.data.bin").read_bytes()
            data += b"\0" * (-len(data) % 4)
            base = DMEM_WORDS - 2048 // 4
            for i in range(0, len(data), 4):
                if dmem[base + i // 4]:
                    raise ValueError(f"{name}: model image overlaps the firmware region")
                dmem[base + i // 4] = int.from_bytes(data[i:i + 4], "little")
            scr = [int(line, 16) for line in (work / "scratch.hex").read_text(encoding="ascii").split()]
            if (len(dmem), len(scr)) != (DMEM_WORDS, SCRATCH_WORDS):
                raise ValueError(f"{name}: compiler images have the wrong size")
            loads = ([(4 * i, w) for i, w in enumerate(imem + [0] * (IMEM_WORDS - len(imem)))]
                     + [(0x10000000 + 4 * i, w) for i, w in enumerate(dmem)]
                     + [(0x10010000 + 4 * i, w) for i, w in enumerate(scr)])
            x = samples(hop * hops, 0x5EED + len(name))
            if kind == "full_scale":
                x = [max(-128, min(127, 3 * value)) for value in x]
            fed = [value for start, end in ranges for value in x[start:end]]
            stream_words = [(fed[i] & 255) | (fed[i + 1] & 255) << 8 | (fed[i + 2] & 255) << 16
                            | (fed[i + 3] & 255) << 24 for i in range(0, len(fed), 4)]
            reference = stream_v2.stream(ir, x, hop, epoch_at=epoch_at)
            # Negative control: the epoch check must be able to fail (no restart gives other logits after it).
            discriminates = (None if epoch_at is None else
                             any(a[:2] != b[:2] for a, b in zip(reference, stream_v2.stream(ir, x, hop))))
            classes = len(ir["classes"])
            expected = [w for h, (logits, best, _) in enumerate(reference)
                        for w in [0xF2000000 | h, *(v & 0xFFFFFFFF for v in logits), best]]
            if len(stream_words) > MAX_INPUTS or len(expected) > MAX_RESULTS:
                raise ValueError(f"{name}: stream exceeds the bench arrays")
            oracle = Oracle(model)
            cross = []
            for h in (0, hops // 2, hops - 1):
                start = epoch_at * hop if epoch_at is not None and h >= epoch_at else 0
                t_end = (h + 1) * hop - 1 - start
                ref = oracle.window(np.array(x[start:(h + 1) * hop], dtype=np.int64), t_end)
                cross.append([int(v) for v in ref["logits"]] == reference[h][0] and int(ref["cls"]) == reference[h][1])
            (work / "load_addr.hex").write_text("".join(f"{a:08x}\n" for a, _ in loads), encoding="ascii", newline="\n")
            (work / "load_word.hex").write_text("".join(f"{w:08x}\n" for _, w in loads), encoding="ascii", newline="\n")
            (work / "stream.hex").write_text("".join(f"{w:08x}\n" for w in stream_words), encoding="ascii", newline="\n")
            output = execute([*wsl, "--cd", work_linux, "--", f"{rtl_linux}/obj_dir/Vtop",
                              f"+inputs={len(stream_words)}", f"+results={len(expected)}"],
                             work, "verilator-run", timeout=1800)
            boots = []
            for boot in range(2):
                words = [int(m.group(1), 16) for m in re.finditer(rf"^V2_OUT {boot} \d+ \d+ ([0-9a-f]+)\r?$",
                                                                   output, re.MULTILINE)]
                line = re.search(rf"^V2_BOOT {boot} ([0-9a-f]+) (\d+) (\d+)\r?$", output, re.MULTILINE)
                got = records(words, classes)
                mismatched = [h for h, (index, logits, best) in enumerate(got)
                              if (index, logits, best) != (h, reference[h][0], reference[h][1])]
                boots.append({"status": line.group(1) if line else None, "words": len(words), "hops": len(got),
                              "consumed": int(line.group(3)) if line else None,
                              "hops_matching_reference": len(got) - len(mismatched),
                              "first_mismatch": mismatched[0] if mismatched else None})
            result = {"model": name, "firmware_variant": kind, "firmware_flags": flags, "epoch_at": epoch_at,
                      "input_words": len(stream_words), "onnx_sha256": receipts["models"][name]["onnx_sha256"], "ir_source_sha256": ir["source_sha256"],
                      "lowered_sha256": sha((work / "model.json").read_bytes()), "hop": hop, "hops": hops,
                      "classes": classes, "head": ir["head"], "imem_words": len(imem),
                      # Hashes in the board bundle's own encoding, so a board run can be tied to this RTL run.
                      "load_sha256": sha("".join(f"{a:08x} {w:08x}\n" for a, w in loads).encode("ascii")),
                      "stream_sha256": sha(b"".join(w.to_bytes(4, "little") for w in stream_words)),
                      "budget": plan.get("budget"), "reference_sha256": sha(json.dumps(reference).encode()),
                      "hardware_oracle_cross_check": cross, "boots": boots,
                      "classes_seen": sorted({best for _, best, _ in reference}),
                      "engine_saturating_frames": saturated(ir, x)}
            report["models"][case] = result
            result["epoch_control_discriminates"] = discriminates
            ok = (all(cross) and discriminates is not False and words and all(b["hops"] == hops and b["hops_matching_reference"] == hops
                                               and b["consumed"] == len(stream_words) for b in boots))
            result["verdict"] = "PASS" if ok else "FAIL"
            if not ok:
                failures.append(case)
        if failures:
            raise ValueError(f"models differ from the reference: {failures}")
        if "V2_DONE" not in output:
            raise ValueError("the RTL bench did not finish")
        report["exit"] = 0
    except (OSError, RuntimeError, ValueError, KeyError, StopIteration, ImportError) as error:
        report["error"] = str(error)
    for path in sorted(scratch.rglob("*")):
        if path.is_file() and (path.suffix in {".stdout", ".stderr", ".json", ".h", ".sv"}
                                or path.name in {"load_addr.hex", "load_word.hex", "stream.hex"}) and "obj_dir" not in path.parts:
            target = evidence / path.relative_to(scratch)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(path.read_bytes())
    report["files_sha256"] = {path.relative_to(evidence).as_posix(): sha(path.read_bytes())
                              for path in sorted(evidence.rglob("*")) if path.is_file()}
    (evidence / "receipt.json").write_text(json.dumps(report, indent=2) + "\n", encoding="ascii", newline="\n")
    print(json.dumps({key: report[key] for key in ("run_id", "exit", "error") if key in report}))
    return report["exit"]


if __name__ == "__main__":
    raise SystemExit(main())
