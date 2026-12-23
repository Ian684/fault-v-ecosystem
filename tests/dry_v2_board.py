"""Offline check of a board session for both 2.0 targets and of the board controls: never board evidence.

run_v2_board.py, run_v2_board_controls.py and run_v2_board_bitstream_negative.py run against FakeBoard, which answers the
commands they send. The JSONL of a case is made from its own RTL run (V2_OUT words and V2_BOOT status of the two boots in
verilator-run.stdout; the bench does not read PROGRAM_STATUS, so pstat is the case's expectation). So the bundles, the
audits, the pinned receipts and the release checker's rules for control receipts are exercised end to end.
Negatives: with one word changed every case must fail, and the controls must notice a runner that programs a changed
bitstream, a board that is not reset between two boots and a free lock. Usage: python tests/dry_v2_board.py
"""
import io
import json
from contextlib import ExitStack, redirect_stdout
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import zlib
from unittest.mock import patch

sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parents[1] / "packages/fault-lab")]
import release_check  # noqa: E402
import run_v2_board as board  # noqa: E402
import run_v2_board_bitstream_negative as negative  # noqa: E402
import run_v2_board_controls as controls  # noqa: E402

EVIDENCE = board.ROOT / "evidence"
FOLDER = "/home/xilinx/fv2_run_1234abcd"
CASES = {board.TARGET: board.DEFAULT_CASES, board.H2T_TARGET: board.H2T_CASES}


def planned(target):
    args = type("A", (), {"cases": CASES[target]})()
    return board.plan(args) if target == board.TARGET else board.plan_h2t(args)


class FakeBoard:
    def __init__(self, target, fault=None):
        self.target, self.fault, self.bit, self.receipts = target, fault, negative.LOCKED_BIT, {}
        self.cases = {}
        for case, _, rtl, inputs, _, expect in planned(target):
            stdout = (rtl / "verilator-run.stdout").read_text()
            self.cases[expect["load_sha256"], tuple(inputs)] = stdout, expect.get("pstat", 1)

    def send(self, local, folder):
        assert folder == FOLDER
        self.manifest = json.loads((local / "manifest.json").read_text())
        raw = (local / "stream.bin").read_bytes()
        self.inputs = tuple(int.from_bytes(raw[i:i + 4], "little") for i in range(0, len(raw), 4))

    def remote(self, command, timeout=None):
        if command.startswith(f"sha256sum {board.RUNNER}"):
            return 0, f"{board.RUNNER_SHA256}  runner\nmock clock\nmock kernel", ""
        if command == f"sha256sum {negative.BIT}":
            return 0, f"{self.bit}  bit", ""
        if command.startswith(f"cp -p {negative.BIT} ") or command.startswith(f"mv -f {negative.BIT}.kept "):
            self.bit = "0" * 64 if command.startswith("cp") else negative.LOCKED_BIT
            return 0, "", ""
        if command.startswith("mktemp "):
            return 0, FOLDER, ""
        if "/var/lib/fv2-board/" in command and board.RUNNER not in command:
            name = command.rsplit("/", 1)[1]
            return (0, self.receipts[name], "") if name in self.receipts else (1, "", "")
        if command in (f"rm -r -- {FOLDER}", "sleep 20"):
            return 0, "", ""
        assert f"sudo -n /usr/bin/python3 {board.RUNNER} {FOLDER} " in command and command.endswith(" --program"), command
        return self.run(command)

    def run(self, command):
        name = command.split()[-2]
        assert board.RUNNER_RECEIPT_NAME.fullmatch(name) and name not in self.receipts, name
        if f"flock -n {controls.LOCK} sleep" in command and self.fault != "free lock":
            return 2, "lock_held\nfv2_board_run: rejected: board is busy: another run holds the lock\n", ""
        manifest = self.manifest
        events = [{"event": "begin", "target": manifest["target"], "mode": manifest["mode"], "inputs": len(self.inputs),
                   "results": manifest["results"], "files_sha256": manifest["files_sha256"]}]
        error = self.program(events)
        events.append({"event": "end", "ok": error is None, **({"error": error} if error else {})})
        self.receipts[name] = "".join(json.dumps(event) + "\n" for event in events)
        return int(error is not None), "", ""

    def program(self, events):
        if self.bit != negative.LOCKED_BIT and self.fault != "bitstream not checked":
            return "fv2.bit differs from the locked manifest"
        events.append({"event": "identity", "id": 0xF2B00100, "candidate": 4, "params": 0x90083128})
        text, pstat = self.cases[self.manifest["files_sha256"]["load.hex"], self.inputs]
        results = self.manifest["results"]
        for boot in range(2):
            words = [int(line.split()[4], 16) for line in text.splitlines() if line.startswith(f"V2_OUT {boot} ")]
            status = next(int(line.split()[2], 16) for line in text.splitlines() if line.startswith(f"V2_BOOT {boot} "))
            if results > len(words):
                return f"deadline after {len(words)} results, STAT {status:#x}"
            stopped = results < len(words)              # the runner stopped reading: 3 hops of 5 words are left over
            start = 15 if stopped and boot and self.fault == "no reset between boots" else 0
            words = words[start:start + results]
            if self.fault == "word changed":
                words[-2] ^= 1                          # a result word of every protocol (latency words are only bounded)
            events.append({"event": "boot", "boot": boot, "status": status, "pstat": pstat, "seconds": 0.0,
                           "entries": [[i + 1, word] for i, word in enumerate(words)], "count": len(words) + 15 * stopped,
                           "crc": zlib.crc32(b"".join(word.to_bytes(4, "little") for word in words)), "pushed": len(self.inputs),
                           "consumed": (results // 5 + 8) * 16 if stopped else len(self.inputs)})
        return None


def session(root, module, *argv, target=board.TARGET, fault=None):
    """One run of a board script against a new FakeBoard: its exit code, its receipt and the release checker's verdict."""
    fake = FakeBoard(target, fault)
    out = io.StringIO()
    with ExitStack() as stack:

        def sdk_case(command, **options):
            assert Path(command[2]).name == "run_v2_board.py" and command[3:] == ["--cases", "sdk"]
            text = io.StringIO()
            with patch.object(sys, "argv", command[2:]), redirect_stdout(text):
                return subprocess.CompletedProcess(command, board.main(), text.getvalue())
        for item in (board, controls, negative):
            stack.enter_context(patch.object(item, "ROOT", root))
            stack.enter_context(patch.object(item, "remote", fake.remote))
        stack.enter_context(patch.object(board, "require_reviewed_runner_for_h2t", lambda: None))    # main checked it
        stack.enter_context(patch.object(board, "send", fake.send))
        stack.enter_context(patch.object(controls, "send", fake.send))
        stack.enter_context(patch.object(board.board_relay, "enabled", lambda: True))
        stack.enter_context(patch.object(subprocess, "run", sdk_case))
        stack.enter_context(patch.object(sys, "argv", [module.__name__, *argv]))
        with redirect_stdout(out):
            code = module.main()
        folder = root / "evidence" / out.getvalue().split("\n")[-2].split(" ")[0]
        receipt = json.loads((folder / "receipt.json").read_bytes())
        follow = receipt.get("after_run_id")
        others = {follow: json.loads((folder.parent / follow / "receipt.json").read_bytes())} if follow else {}
        lock = json.loads((root / "contracts/target.lock.json").read_bytes())
        contracts = {entry["id"]: entry for entry in lock["v2_targets"]}
        issue = release_check.pass_receipt_issue(receipt, contracts, folder=folder, row_receipts=others)
    return code, receipt, issue


def rehearse(root):
    for run in board.RECEIPT_SHA256:
        for path in (EVIDENCE / run).rglob("*"):
            if path.name == "receipt.json" or path.suffix in (".hex", ".stdout"):
                target = root / "evidence" / path.relative_to(EVIDENCE)
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(path, target)
    shutil.copytree(board.ROOT / "contracts", root / "contracts")
    count = 0
    for target, cases in CASES.items():
        code, receipt, issue = session(root, board, "--target", target, target=target)
        verdicts = {case: found["verdict"] for case, found in receipt["cases"].items()}
        assert (code, issue) == (0, None) and list(verdicts) == cases and set(verdicts.values()) == {"PASS"}, (issue, receipt.get("error"))
        code, receipt, _ = session(root, board, "--target", target, target=target, fault="word changed")
        assert code == 1 and {found["verdict"] for found in receipt["cases"].values()} == {"FAIL"}, receipt
        count += len(cases)
    for module, fault in ((controls, "no reset between boots"), (controls, "free lock"), (negative, "bitstream not checked")):
        code, receipt, issue = session(root, module)
        assert (code, issue) == (0, None), (issue, receipt)
        code, receipt, issue = session(root, module, fault=fault)
        assert code == 1 and issue == "FAILED_RECEIPT", (fault, issue, receipt)
    print(f"Offline board session passed: {count} cases PASS from their RTL runs, every changed case FAILS, the controls "
          "pass and notice 3 faults. No board access.")


def main():
    board.require_reviewed_runner_for_h2t()
    with tempfile.TemporaryDirectory(prefix="fv-dry-board-") as temp:
        rehearse(Path(temp))


if __name__ == "__main__":
    main()
