"""Offline REL01 integration check with archived JSONL responses, never board evidence."""
import io
import json
from contextlib import redirect_stdout
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from unittest.mock import patch

import run_release_profile as profile
import run_v2_board as board
import run_v2_board_reaudit as review


def main():
    source = board.ROOT
    archive = source / "evidence"
    standard = "k7-v2-board-20261213T132314Z-d81702d1"
    hal = "k7-v2-board-20261213T132744Z-404e3776"
    folder = "/home/xilinx/fv2_run_1234abcd"
    result = {"steps": {}}
    current = {}
    real_bundle = board.bundle

    def bundle(folder, *rest):
        current["case"] = folder.name
        return real_bundle(folder, *rest)

    def remote(command, **kwargs):
        if command.startswith("sha256sum "):
            return 0, board.RUNNER_SHA256 + " runner\nmock clock\nmock kernel", ""
        if command.startswith("mktemp "):
            return 0, folder, ""
        if command.startswith("cat /var/lib/fv2-board/"):
            case = current["case"]  # receipt names may be truncated; the case is the last bundle built
            assert board.RUNNER_RECEIPT_NAME.fullmatch(command.rsplit("/", 1)[1]), command
            return 0, (archive / (hal if case == "os_seq" else standard) / f"{case}.jsonl").read_text(), ""
        if command.startswith("sudo -n ") or command == "rm -r -- " + folder:
            return 0, "", ""
        raise AssertionError(command)

    def call(name, argv, cwd, timeout, check):
        out = io.StringIO()
        with patch.object(sys, "argv", argv[2:]), redirect_stdout(out):
            if name == "board":
                with patch.object(subprocess, "run", return_value=subprocess.CompletedProcess([], 0)) as scp, \
                        patch.object(board, "bundle", bundle):
                    code = board.main()
                    assert scp.call_count == 17
            else:
                code = review.main()
        if code:
            raise AssertionError(out.getvalue())
        result["steps"][name] = {"exit": code}
        return out.getvalue().encode()

    with tempfile.TemporaryDirectory(dir=source) as temp:
        root = Path(temp)
        checkout = root / "clean"
        evidence = checkout / "evidence"
        (root / "evidence").mkdir()
        (checkout / "contracts").mkdir(parents=True)
        shutil.copy(source / "contracts/target.lock.json", checkout / "contracts")
        for run in [*review.RECEIPTS, *review.OS_SEQ_RECEIPTS, *board.RECEIPT_SHA256, "k9-rel01-offline-20261217"]:
            for path in (archive / run).rglob("*"):
                if path.name == "receipt.json" or path.suffix in (".hex", ".jsonl"):
                    target = evidence / path.relative_to(archive)
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(path, target)
        # Public CLI builds run separately in the pinned offline re-audit.
        with patch.object(profile, "ROOT", root), patch.object(board, "ROOT", checkout), \
                patch.object(review, "ROOT", checkout), patch.object(board, "remote", remote), \
                patch.object(review, "cli_load_list", return_value=None):
            profile.run_board(checkout, sys.executable, call, result)
        audit = json.loads((root / "evidence" / result["board_reaudit"]["run_id"] / "receipt.json").read_bytes())
        new = result["board"]["run_id"]
        assert set(audit["receipts"]) == {*review.RECEIPTS, *review.OS_SEQ_RECEIPTS, new}
        assert len(audit["receipts"][new]["cases"]) == 17
        print("Offline replay passed: 5 pinned records plus 17 mocked cases including os_seq. No board access.")


if __name__ == "__main__":
    main()
