"""INT07 on the 2.0 board: the installed runner refuses a bitstream that differs from the locked manifest.

The owner (root) appends one byte to /usr/local/share/fv2-board/fv2.bit for this run and restores it afterwards;
the agent cannot write there (root-owned). This script checks the installed file really differs from the locked
hash (it is world-readable), uploads the valid SDK bundle, runs the runner through the one sudo rule and judges the
receipt: refused with the bitstream reason, no PL identity read, no boot, no result. Run the normal sdk case
afterwards (tests/run_v2_board.py --cases sdk) to show the restored file works again.
Usage: python tests/run_v2_board_bitstream_negative.py
"""
from datetime import datetime, timezone
import json
import subprocess
from uuid import uuid4

from run_v2_board import (HOST, KEY, REMOTE_FOLDER, ROOT, RUNNER, RUNNER_SHA256, SSH, TARGET, bundle, linux, plan, remote,
                          safe, sha)

BIT = "/usr/local/share/fv2-board/fv2.bit"
LOCKED_BIT = "c7637854ee5887e1a43d6dafcbabd6dcff1b5d9d77621628370f24f5c45949bf"


def main():
    run_id = datetime.now(timezone.utc).strftime("k8-v2-board-bitstream-negative-%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    evidence, scratch = ROOT / "evidence" / run_id, ROOT / ".tooling" / run_id
    evidence.mkdir()
    report = {"run_id": run_id, "exit": 1, "evidence_level": "BOARD_MEASURED", "target": TARGET,
              "acceptance_row": "INT07", "control": "installed fv2.bit altered by the owner (one byte appended)",
              "runner": RUNNER}
    try:
        code, out, _ = remote(f"sha256sum {RUNNER} {BIT}; stat -c '%U %s' {BIT}")
        lines = out.split("\n")
        report["board"] = {"runner_sha256": lines[0].split()[0], "installed_bit_sha256": lines[1].split()[0],
                           "installed_bit_owner_size": lines[2].strip()}
        if code or report["board"]["runner_sha256"] != RUNNER_SHA256:
            raise ValueError("installed board runner differs from the reviewed runner")
        if report["board"]["installed_bit_sha256"] == LOCKED_BIT:
            raise ValueError("the installed bitstream is the locked one: the control is not in place")
        args = type("A", (), {"cases": ["sdk"]})()
        case, mode, rtl, inputs, results, _ = plan(args)[0]
        files = bundle(scratch / case, mode, rtl, inputs, results)
        code, out, err = remote("mktemp -d /home/xilinx/fv2_run_XXXXXXXX")
        folder = out.strip()
        if code or not REMOTE_FOLDER.fullmatch(folder):
            raise ValueError("cannot create a remote folder")
        copied = subprocess.run([*SSH, "scp", "-q", *KEY, *(f"{linux(scratch / case)}/{name}" for name in
                                 ("manifest.json", "load.hex", "stream.bin")), f"{HOST}:{folder}/"],
                                capture_output=True, timeout=300)
        if copied.returncode:
            raise ValueError("upload failed")
        name = safe(f"{run_id}.jsonl")
        code, out, err = remote(f"sudo -n /usr/bin/python3 {RUNNER} {safe(folder, REMOTE_FOLDER)} {name} --program", timeout=900)
        _, raw, _ = remote(f"cat /var/lib/fv2-board/{name}")
        remote(f"rm -r -- {safe(folder, REMOTE_FOLDER)}")
        (evidence / "runner.jsonl").write_text(raw, encoding="utf-8", newline="\n")
        (evidence / "runner.stderr").write_text(err, encoding="utf-8", newline="\n")
        events = [json.loads(line) for line in raw.splitlines() if line.strip()]
        kinds = [e["event"] for e in events]
        end = events[-1] if events else {}
        report.update(runner_exit=code, events=kinds, end=end, bundle_sha256=files)
        refused = (code != 0 and kinds == ["begin", "end"] and end.get("ok") is False
                   and end.get("error") == "fv2.bit differs from the locked manifest"
                   and events[0].get("files_sha256") == files)
        report["verdict"] = "PASS" if refused else "FAIL"
        if not refused:
            raise ValueError("the runner did not refuse the altered bitstream as required")
        report["exit"] = 0
    except (OSError, ValueError, KeyError, IndexError, subprocess.SubprocessError) as error:
        report["error"] = str(error)
    report["files_sha256"] = {p.name: sha(p.read_bytes()) for p in sorted(evidence.iterdir()) if p.is_file()}
    (evidence / "receipt.json").write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(run_id, report["exit"], report.get("error", ""))
    return report["exit"]


if __name__ == "__main__":
    raise SystemExit(main())
