"""2.0 stream state across reset on the 2.0 RTL (OS03 / INT07 on the adopted target fv2-pynq-k4_75).

The bound firmware owns the stream; the host's only controls are CTRL (hold/load, run) and the FIFOs. Using the
pu3_gap image and stream that passed RTL and the board, one bench run interrupts the stream with a reset (CTRL=2)
in three ways and then reloads and runs the full stream:
  A. after reading 10 hop records, with the whole stream already fed;
  B. in the middle of a hop's input (half of hop 11's words fed);
  C. with output records still unread in the FIFO.
After each interruption the next boot must start a new epoch: the first word is hop 0's header, every hop equals
the stream_v2 reference computed from reset, no record of the interrupted epoch is delivered, and OUT_COUNT/OUT_CRC
count only the new boot's words. Expectations come from stream_v2 (recomputed, tied to the RTL receipt by hash).
Usage: python tests/run_v2_stream_state.py --hardware ../Fault_V2_Diamond/fault-v
"""
import argparse
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess
import sys
from uuid import uuid4
import zlib

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT))
import run_v2_board as board  # noqa: E402
from run_v2_sdk import RTL_ORDER, RTL_TAIL  # noqa: E402
from fv import CONTRACTS, hardware_blob, read_json, verify_v2_targets  # noqa: E402

CASE = "pu3_gap"
SCENARIOS = {"A": "reset after 10 hops, stream fully fed", "B": "reset in the middle of hop 11's input",
             "C": "reset with unread records in the output FIFO"}


def sha(data):
    return sha256(data).hexdigest()


def bench(original, loads, inputs, record, hops, hop_words):
    head = original[original.index("module tb_board"):original.index("    string fi,")].replace("32'hC02", "32'd4")
    full = hops * record
    return head + f"""
    localparam int LOADS = {loads}, INPUTS = {inputs}, FULL = {full};
    logic [31:0] load_addr[LOADS], load_word[LOADS], input_words[INPUTS];
    logic [31:0] value, status, level, stamp, word;
    integer sent, got, feed_limit, read_limit, wait_polls;
    task automatic boot_load();
        axw(8'h00, 32'h2);
        for (int i = 0; i < LOADS; i++) begin
            axw(8'h08, load_addr[i]);
            axw(8'h0c, load_word[i]);
            do axr(8'h04, status); while (status[1]);
            if (status[7]) $fatal(1, "boot write rejected");
        end
    endtask
    // Run one boot: feed up to feed_limit words, read up to read_limit words, then wait wait_polls more polls.
    task automatic run_boot(input string tag);
        axw(8'h00, 32'h1);
        sent = 0; got = 0;
        for (int poll = 0; poll < 4000000 && (got < read_limit || wait_polls > 0); poll++) begin
            if (got >= read_limit) wait_polls--;
            if (sent < feed_limit) begin
                axr(8'h14, level);
                for (int b = 0; b < 64 && b < 512 - level && sent < feed_limit; b++) begin
                    axw(8'h10, input_words[sent]); sent++;
                end
            end
            axr(8'h20, level);
            for (int i = 0; i < level && got < read_limit; i++) begin
                axr(8'h18, stamp); axr(8'h1c, word);
                $display("V2_OUT %s %0d %0d %08h", tag, got, stamp, word); got++;
            end
            axr(8'h04, status);
            if (status[7]) break;
        end
        axr(8'h20, level); $display("V2_LEVEL_BEFORE_RESET %s %0d", tag, level);
        axr(8'h30, value); $display("V2_COUNT %s %0d", tag, value);
        axr(8'h2c, value); $display("V2_CRC %s %08h", tag, value);
        axr(8'h34, value); $display("V2_CONSUMED %s %0d %0d %08h", tag, value, sent, status);
    endtask
    initial begin
        $readmemh("load_addr.hex", load_addr);
        $readmemh("load_word.hex", load_word);
        $readmemh("stream.hex", input_words);
        repeat (4) @(posedge clk);
        @(negedge clk); resetn = 1;
        // A: whole stream fed, 10 hops read, then reset.
        boot_load(); feed_limit = INPUTS; read_limit = 10 * {record}; wait_polls = 0; run_boot("A_int");
        boot_load(); axr(8'h20, level); $display("V2_LEVEL_AFTER_LOAD A %0d", level);
        feed_limit = INPUTS; read_limit = FULL; wait_polls = 2000; run_boot("A_new");
        // B: half of hop 11's input fed, all hops 0-10 read, then reset mid-hop.
        boot_load(); feed_limit = {11 * hop_words + hop_words // 2}; read_limit = 11 * {record}; wait_polls = 20000;
        run_boot("B_int");
        boot_load(); axr(8'h20, level); $display("V2_LEVEL_AFTER_LOAD B %0d", level);
        feed_limit = INPUTS; read_limit = FULL; wait_polls = 2000; run_boot("B_new");
        // C: whole stream fed, nothing read while 5 hops complete (records left in the FIFO), then reset.
        boot_load(); feed_limit = INPUTS; read_limit = 0; wait_polls = 200000; run_boot("C_int");
        boot_load(); axr(8'h20, level); $display("V2_LEVEL_AFTER_LOAD C %0d", level);
        feed_limit = INPUTS; read_limit = FULL; wait_polls = 2000; run_boot("C_new");
        axw(8'h00, 32'h0);
        $display("V2_DONE");
        $finish;
    end
    initial begin #60s; $fatal(1, "watchdog expired"); end
endmodule
"""


def execute(command, cwd, timeout=1800):
    done = subprocess.run(command, cwd=cwd, capture_output=True, timeout=timeout)
    (cwd / "last.stderr").write_bytes(done.stderr)
    if done.returncode:
        raise ValueError(f"{command[-1]} failed: {done.stderr.decode(errors='replace')[-400:]}")
    return done.stdout.decode("utf-8", "replace")


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--hardware", required=True, type=Path)
    cli.add_argument("--wsl", default="Ubuntu-D")
    args = cli.parse_args()
    run_id = datetime.now(timezone.utc).strftime("k7-v2-stream-state-%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    evidence, scratch = ROOT / "evidence" / run_id, ROOT / ".tooling" / run_id
    evidence.mkdir()
    scratch.mkdir()
    report = {"run_id": run_id, "exit": 1, "evidence_level": "SIM", "target": "fv2-pynq-k4_75", "case": CASE,
              "scope": "2.0 RTL: stream epoch, reset mid-stream, stale-record rejection, per-boot counters",
              "scenarios": {}}
    try:
        verify_v2_targets(args.hardware)
        entry = next(item for item in read_json((CONTRACTS / "target.lock.json").read_bytes())["v2_targets"]
                     if item["id"] == "fv2-pynq-k4_75")
        manifest = read_json((CONTRACTS / entry["manifest"]).read_bytes())
        report.update(hardware_commit=entry["hardware_commit"], contract_sha256=entry["contract_sha256"],
                      target_status=entry["status"])
        reference, stream, classes, hops, *_ = board.nn_reference(CASE)
        nn = board.receipt(board.NN_RUN)
        if sha(json.dumps(reference).encode()) != nn["models"][CASE]["reference_sha256"]:
            raise ValueError("recomputed reference differs from the RTL receipt")
        record = classes + 2
        expected = [w for h, (logits, best, _) in enumerate(reference)
                    for w in [0xF2000000 | h, *(v & 0xFFFFFFFF for v in logits), best]]
        source = ROOT / "evidence" / board.NN_RUN / CASE
        if board.words_of(source / "stream.hex") != stream:
            raise ValueError("RTL stream differs from the recomputed stream")
        for name in ("load_addr.hex", "load_word.hex", "stream.hex"):
            (scratch / name).write_bytes((source / name).read_bytes())
        report["inputs_sha256"] = {name: sha((scratch / name).read_bytes()) for name in ("load_addr.hex", "load_word.hex", "stream.hex")}
        paths = [name for name in manifest["bitstream_sources"] if name.endswith((".sv", ".v"))]
        if paths[:2] != RTL_ORDER or not set(RTL_TAIL) <= set(paths):
            raise ValueError("manifest bitstream sources lack the expected 2.0 SoC files")
        for name in paths:
            raw = hardware_blob(args.hardware, entry["hardware_commit"], name)
            if sha(raw) != manifest["bitstream_sources"][name]["git_blob_sha256"]:
                raise ValueError(f"RTL source not bound by the manifest: {name}")
            if name.endswith("/fv2_soc.sv"):
                raw = raw.replace(b"sin_valid = 1'b0", b"sin_valid").replace(b"sin_data = 32'd0", b"sin_data")
            (scratch / Path(name).name).write_bytes(raw)
        tb = hardware_blob(args.hardware, entry["hardware_commit"], "v2/verify/board/tb_board.sv").decode("ascii")
        loads = len(board.words_of(scratch / "load_addr.hex"))
        hop_words = len(stream) // hops
        (scratch / "tb_board.sv").write_text(bench(tb, loads, len(stream), record, hops, hop_words), encoding="ascii")
        (scratch / "top.sv").write_text("module top; tb_board #(.CPU_REQ_REG(1),.CPU_REQ_DEC(1)) t(); endmodule\n",
                                        encoding="ascii")
        wsl = ["wsl", "-d", args.wsl]
        linux = execute([*wsl, "--", "wslpath", "-a", scratch.as_posix()], scratch).strip()
        execute([*wsl, "--cd", linux, "--", "verilator", "--binary", "--timing", "-Wno-fatal", "-j", "4",
                 "--top-module", "top", *(Path(name).name for name in paths), "tb_board.sv", "top.sv"], scratch)
        output = execute([*wsl, "--cd", linux, "--", "./obj_dir/Vtop"], scratch)
        (evidence / "verilator-run.stdout").write_text(output, encoding="utf-8", newline="\n")
        if "V2_DONE" not in output:
            raise ValueError("the bench did not finish")

        def grab(tag, label):
            return [line.split()[2:] for line in output.splitlines() if line.startswith(f"{tag} {label} ")]

        ok = True
        for label in SCENARIOS:
            interrupted = [int(row[2], 16) for row in grab("V2_OUT", f"{label}_int")]
            fresh = [int(row[2], 16) for row in grab("V2_OUT", f"{label}_new")]
            count = int(grab("V2_COUNT", f"{label}_new")[0][0])
            crc = int(grab("V2_CRC", f"{label}_new")[0][0], 16)
            consumed, pushed = (int(v) for v in grab("V2_CONSUMED", f"{label}_new")[0][:2])
            before = int(grab("V2_LEVEL_BEFORE_RESET", f"{label}_int")[0][0])
            after = int(re.search(rf"^V2_LEVEL_AFTER_LOAD {label} (\d+)", output, re.M).group(1))
            raw = b"".join(w.to_bytes(4, "little") for w in fresh)
            item = {"description": SCENARIOS[label], "interrupted_words_read": len(interrupted),
                    "interrupted_prefix_matches_reference": interrupted == expected[:len(interrupted)],
                    "fifo_level_before_reset": before, "fifo_level_after_reset_and_load": after,
                    "new_boot_words": len(fresh), "new_boot_equals_reference_from_reset": fresh == expected,
                    "new_boot_first_word": f"{fresh[0]:08x}" if fresh else None,
                    "count_and_crc_cover_new_boot_only": count == len(fresh) and crc == zlib.crc32(raw),
                    "consumed_equals_pushed": consumed == pushed == len(stream)}
            if label == "C":
                item["records_pending_at_reset"] = before > 0
            good = (item["interrupted_prefix_matches_reference"] and after == 0 and fresh == expected
                    and item["count_and_crc_cover_new_boot_only"] and item["consumed_equals_pushed"]
                    and (label != "C" or before > 0))
            item["verdict"] = "PASS" if good else "FAIL"
            ok = ok and good
            report["scenarios"][label] = item
        if not ok:
            raise ValueError("a stream-state scenario failed")
        report["exit"] = 0
    except (OSError, ValueError, KeyError, StopIteration, subprocess.SubprocessError, IndexError) as error:
        report["error"] = str(error)
    report["files_sha256"] = {p.name: sha(p.read_bytes()) for p in sorted(evidence.iterdir()) if p.is_file()}
    (evidence / "receipt.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(run_id, report["exit"], report.get("error", ""))
    return report["exit"]


if __name__ == "__main__":
    raise SystemExit(main())
