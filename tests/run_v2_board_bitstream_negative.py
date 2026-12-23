"""INT07 on the 2.0 board: the installed runner refuses a bitstream that differs from the locked manifest.

One byte is appended to the installed copy of the bitstream (the session installed it, and the kept copy goes back in
every case). The runner must refuse the valid SDK bundle for that reason: no PL identity read, no boot, no result. Then
the locked file is checked again and the normal sdk case (tests/run_v2_board.py --cases sdk) must pass.
Runs through the owner's root shell (ADR 0044). Usage: python tests/run_v2_board_bitstream_negative.py
"""
import argparse
from datetime import datetime, timezone
import json
import subprocess
import sys
from uuid import uuid4

from run_v2_board import ROOT, RUNNER, RUNNER_SHA256, TARGET, bundle, plan, remote, sha
from run_v2_board_controls import header, run_runner

BIT = "/usr/local/share/fv2-board/fv2.bit"
LOCKED_BIT = json.loads((ROOT / f"contracts/{TARGET}.target.json").read_bytes())["board"]["bitstream"]["sha256"]


def installed_bit():
    code, out, err = remote(f"sha256sum {BIT}")
    if code:
        raise ValueError(f"cannot read the installed bitstream: {err}")
    return out.split()[0]


def main():
    argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter).parse_args()
    run_id = datetime.now(timezone.utc).strftime("k8-v2-board-bitstream-negative-%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    evidence, scratch = ROOT / "evidence" / run_id, ROOT / ".tooling" / run_id
    report = {**header(run_id), "acceptance_rows": ["INT07"], "control": "bitstream", "refused_before_programming": True,
              "change": "one byte appended to the installed fv2.bit, taken back afterwards"}
    evidence.mkdir()
    try:
        code, out, _ = remote(f"sha256sum {RUNNER}")
        report["board"] = {"runner_sha256": (out.split() or [""])[0]}
        if code or report["board"]["runner_sha256"] != RUNNER_SHA256:
            raise ValueError("installed board runner differs from the reviewed runner")
        if installed_bit() != LOCKED_BIT:
            raise ValueError("the installed bitstream is not the locked one before the control")
        case, mode, rtl, inputs, results, _ = plan(type("A", (), {"cases": ["sdk"]})())[0]
        files = bundle(scratch / case, mode, rtl, inputs, results)
        try:
            code, _, err = remote(f"cp -p {BIT} {BIT}.kept && echo >> {BIT}")
            report["board"]["altered_bit_sha256"] = installed_bit()
            if code or report["board"]["altered_bit_sha256"] == LOCKED_BIT:
                raise ValueError(f"the installed bitstream could not be changed: {err}")
            code, text, raw = run_runner(scratch / case, f"{run_id}.jsonl")
        finally:
            remote(f"mv -f {BIT}.kept {BIT}")
            report["board"]["restored_bit_sha256"] = installed_bit()
        (evidence / "bitstream.jsonl").write_text(raw or "", encoding="utf-8", newline="\n")
        (evidence / "runner.txt").write_text(text, encoding="utf-8", newline="\n")
        events = [json.loads(line) for line in (raw or "").splitlines() if line.strip()]
        kinds = [e["event"] for e in events]
        end = events[-1] if events else {}
        report.update(runner_exit=code, events=kinds, end=end, bundle_sha256=files)
        refused = (code != 0 and kinds == ["begin", "end"] and end.get("ok") is False
                   and end.get("error") == "fv2.bit differs from the locked manifest"
                   and events[0].get("files_sha256") == files)
        report["verdict"] = "PASS" if refused else "FAIL"
        if not refused:
            raise ValueError("the runner did not refuse the altered bitstream as required")
        if report["board"]["restored_bit_sha256"] != LOCKED_BIT:
            raise ValueError("the installed bitstream was not restored")
        after = subprocess.run([sys.executable, "-B", str(ROOT / "tests/run_v2_board.py"), "--cases", "sdk"],
                               capture_output=True, text=True, timeout=900)
        report["after_run_id"] = (after.stdout.split("\n")[-2:] or [""])[0].split(" ")[0]
        if after.returncode:
            raise ValueError("the normal sdk case failed after the bitstream was restored")
        report["exit"] = 0
    except (OSError, ValueError, KeyError, IndexError, subprocess.SubprocessError) as error:
        report["error"] = str(error)
    report["files_sha256"] = {p.name: sha(p.read_bytes()) for p in sorted(evidence.iterdir()) if p.is_file()}
    (evidence / "receipt.json").write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(run_id, report["exit"], report.get("error", ""))
    return report["exit"]


if __name__ == "__main__":
    raise SystemExit(main())
