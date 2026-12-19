"""Offline check of the fv2-pynq-h2t-k4_62 board session pipeline (ADR 0043): never board evidence.

run_v2_board.py --target fv2-pynq-h2t-k4_62 runs with the remote side mocked. Each case's "board" JSONL is
synthesised from its own RTL run (V2_OUT words and V2_BOOT status of the two boots in verilator-run.stdout; the
bench does not read PROGRAM_STATUS, so pstat is filled with the case's expectation), so the bundles, the audit
kinds and the pinned receipts are exercised end to end. A control flips the second-to-last output word (a result word) of every case and
requires every case to fail. Usage: python tests/dry_h2t_board.py
"""
import io
import json
from contextlib import redirect_stdout
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import zlib
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_v2_board as board  # noqa: E402

FOLDER = "/home/xilinx/fv2_run_1234abcd"
STDOUT = {"sdk": ("sdk", ""), "os_seq": ("os_seq", "hal"), "int04_interleaved": ("int04", "interleaved"),
          "int04_solo": ("int04", "solo"), "o02": ("o02", "kernel")}


def rtl_stdout(case):
    run, sub = STDOUT.get(case, ("os", case) if case in board.OS_CASES else ("nn", case))
    return (board.ROOT / "evidence" / board.H2T_RUNS[run] / sub / "verilator-run.stdout").read_text()


def synthesise(case, plan, flip):
    _, mode, _, inputs, results, expect = plan[case]
    text = rtl_stdout(case)
    files = {}
    events = [{"event": "begin", "target": board.H2T_TARGET, "mode": mode, "inputs": len(inputs), "results": results}]
    events.append({"event": "identity", "id": 0xF2B00100, "candidate": 4, "params": 0x90083128})
    for boot in range(2):
        words = [int(line.split()[4], 16) for line in text.splitlines() if line.startswith(f"V2_OUT {boot} ")][:results]
        status = next(int(line.split()[2], 16) for line in text.splitlines() if line.startswith(f"V2_BOOT {boot} "))
        if flip:
            words[-2] ^= 1                 # a result word of every protocol (latency words are only bounded)
        raw = b"".join(w.to_bytes(4, "little") for w in words)
        events.append({"event": "boot", "boot": boot, "status": status, "pstat": expect.get("pstat", 1),
                       "entries": [[i + 1, w] for i, w in enumerate(words)], "crc": zlib.crc32(raw), "count": len(words),
                       "pushed": len(inputs), "consumed": len(inputs), "seconds": 0.0})
    events.append({"event": "end", "ok": True})
    return events, files


def run(flip):
    args = type("A", (), {"cases": board.H2T_CASES})()
    plan = {c[0]: c for c in board.plan_h2t(args)}
    bundles = {}
    real_bundle = board.bundle

    def bundle(folder, *rest):
        files = real_bundle(folder, *rest)
        bundles[folder.name] = files
        bundles["current"] = folder.name  # receipt names may be truncated; the case is the last bundle built
        return files

    def remote(command, **kwargs):
        if command.startswith("sha256sum "):
            return 0, board.RUNNER_SHA256 + " runner\nmock clock\nmock kernel", ""
        if command.startswith("mktemp "):
            return 0, FOLDER, ""
        if command.startswith("cat /var/lib/fv2-board/"):
            case = bundles["current"]
            assert board.RUNNER_RECEIPT_NAME.fullmatch(command.rsplit("/", 1)[1]), command
            events, _ = synthesise(case, plan, flip)
            events[0]["files_sha256"] = bundles[case]
            return 0, "".join(json.dumps(e) + "\n" for e in events), ""
        if command.startswith("sudo -n ") or command == "rm -r -- " + FOLDER:
            return 0, "", ""
        raise AssertionError(command)

    with tempfile.TemporaryDirectory(dir=board.ROOT / ".tooling") as temp:
        out = io.StringIO()
        evidence = Path(temp) / "evidence"
        shutil.copytree(board.ROOT / "evidence", evidence, dirs_exist_ok=True,
                        ignore=lambda d, names: [n for n in names if Path(d) == board.ROOT / "evidence"
                                                 and n not in {*board.H2T_RUNS.values(), board.H2T_INPUTS}])
        (Path(temp) / "contracts").mkdir()
        shutil.copy(board.ROOT / "contracts/target.lock.json", Path(temp) / "contracts")
        with patch.object(board, "remote", remote), patch.object(board, "bundle", bundle), \
                patch.object(board, "require_reviewed_runner_for_h2t", lambda: None), \
                patch.object(subprocess, "run", return_value=subprocess.CompletedProcess([], 0)), \
                patch.object(sys, "argv", ["run_v2_board.py", "--target", board.H2T_TARGET]), \
                patch.object(board, "ROOT", Path(temp)), redirect_stdout(out):
            code = board.main()
        record = json.loads(next((Path(temp) / "evidence").glob("k8-v2-h2t-board-*/receipt.json")).read_bytes())
    return code, {case: found["verdict"] for case, found in record["cases"].items()}, record.get("error")


def main():
    code, verdicts, error = run(False)
    assert code == 0 and len(verdicts) == len(board.H2T_CASES) and set(verdicts.values()) == {"PASS"}, (error, verdicts)
    code, flipped, _ = run(True)
    assert code == 1 and set(flipped.values()) == {"FAIL"}, flipped
    print(f"Offline h2t board pipeline passed: {len(verdicts)} cases PASS from their RTL runs, every flipped case "
          "FAILS. No board access.")


if __name__ == "__main__":
    main()
