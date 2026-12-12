"""2.0 board controls through the installed runner (no owner action), from the INT07/SDK07 review
(evidence/k5-int07-sdk07-review-20261211):

- reset_boundary (INT07): pu3_gap streamed with `results` = the first READ_HOPS hops while the whole input stream is
  offered, so when the runner stops reading, the firmware has already written records it never read. The runner
  then resets the SoC (CTRL=2) and boots again. Pass: each boot's records are exactly hops 0..READ_HOPS-1 of the
  stream_v2 reference (the second boot starts again at hop 0: no record of the interrupted epoch is delivered),
  OUT_COUNT (words the firmware wrote in this boot) lies between the words read and what this boot's consumed input
  can produce (a carried-over counter would exceed it), and OUT_COUNT > words read with consumed > (READ_HOPS + 1)
  hops of input proves unread records existed at the reset. (OUT_CRC covers all written words, so it is not judged
  against the words read.) The first attempt 012758Z (kept) judged OUT_COUNT as words read and lost the runner's
  exit code to local shell expansion.
- lock_contention (SDK07): the board lock /run/lock/fault-v-board.lock is held by another process; the runner must
  refuse without creating a receipt (so it never reached the PL).
- deadline (SDK07): the SDK bundle with one more result than the program produces; the runner must stop at its
  deadline with end ok=false "deadline after N results" (N = what the program produced, PL identity checked, no
  boot record), leaving the SoC in reset.
After each control the normal SDK case runs again and must pass (recovery). Judged only against the references
of tests/run_v2_board.py (stream_v2, the SDK oracle), never against the runner's own claims.
Usage: python tests/run_v2_board_controls.py
"""
from datetime import datetime, timezone
import json
import subprocess
from uuid import uuid4

from run_v2_board import (HOST, KEY, REMOTE_FOLDER, ROOT, RUNNER, RUNNER_SHA256, SSH, TARGET, audit, bundle, linux, plan, safe,
                          records, remote, sha)

LOCK = "/run/lock/fault-v-board.lock"
# The hardened runner names the refusal; runner 3c6af13f (2026-12-11 receipt) printed the generic file-access text.
BUSY_MESSAGE = ("fv2_board_run: rejected: file access failed" if RUNNER_SHA256.startswith("3c6af13f")
                else "fv2_board_run: rejected: board is busy")
READ_HOPS = 10


def upload(local, label):
    code, out, _ = remote("mktemp -d /home/xilinx/fv2_run_XXXXXXXX")
    folder = out.strip()
    if code or not REMOTE_FOLDER.fullmatch(folder):
        raise ValueError("cannot create a remote folder")
    copied = subprocess.run([*SSH, "scp", "-q", *KEY, *(f"{linux(local)}/{name}" for name in
                             ("manifest.json", "load.hex", "stream.bin")), f"{HOST}:{folder}/"],
                            capture_output=True, timeout=300)
    if copied.returncode:
        raise ValueError(f"{label}: upload failed")
    return folder


def run_runner(folder, name, prefix="", timeout=900):
    folder, name = safe(folder, REMOTE_FOLDER), safe(name)
    code, out, err = remote(f"{prefix}sudo -n /usr/bin/python3 {RUNNER} {folder} {name} --program; echo rc=\\$?",  # \$: WSL's shell would expand $? locally
                            timeout=timeout)
    rc = int(out.strip().rsplit("rc=", 1)[1]) if "rc=" in out else None
    exists, raw, _ = remote(f"test -f /var/lib/fv2-board/{name} && cat /var/lib/fv2-board/{name}")
    remote(f"rm -r -- {folder}")
    return rc, out, err, (raw if exists == 0 else None)


def main():
    run_id = datetime.now(timezone.utc).strftime("k8-v2-board-controls-%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    evidence, scratch = ROOT / "evidence" / run_id, ROOT / ".tooling" / run_id
    evidence.mkdir()
    report = {"run_id": run_id, "exit": 1, "evidence_level": "BOARD_MEASURED", "target": TARGET,
              "acceptance_rows": ["INT07", "SDK07"], "runner": RUNNER, "controls": {}}
    failures = []
    try:
        code, out, _ = remote(f"sha256sum {RUNNER}; date -u +%Y-%m-%dT%H:%M:%SZ")
        lines = out.split("\n")
        report["board"] = {"runner_sha256": lines[0].split()[0], "board_clock_utc": lines[1],
                           "host_utc": datetime.now(timezone.utc).isoformat()}
        if code or report["board"]["runner_sha256"] != RUNNER_SHA256:
            raise ValueError("installed board runner differs from the reviewed runner")
        A = type("A", (), {})
        sdk_args, nn_args = A(), A()
        sdk_args.cases, nn_args.cases = ["sdk"], ["pu3_gap"]
        sdk = plan(sdk_args)[0]
        gap = plan(nn_args)[0]

        def normal(label):
            case, mode, rtl, inputs, results, expect = sdk
            local = scratch / f"normal-{label}"
            files = bundle(local, mode, rtl, inputs, results)
            name = f"{run_id}-normal-{label}.jsonl"
            rc, out, err, raw = run_runner(upload(local, label), name)
            (evidence / f"normal-{label}.jsonl").write_text(raw or "", encoding="utf-8", newline="\n")
            events = [json.loads(line) for line in (raw or "").splitlines() if line.strip()]
            found = audit("sdk", case, events, expect, files, inputs, mode) if events else {"verdict": "FAIL"}
            return {"runner_exit": rc, "verdict": found["verdict"]}

        # 1. reset boundary (INT07)
        case, mode, rtl, inputs, _, expect = gap
        classes, hop = expect["classes"], 64
        results = READ_HOPS * (classes + 2)
        local = scratch / "reset_boundary"
        files = bundle(local, mode, rtl, inputs, results)
        name = f"{run_id}-reset_boundary.jsonl"
        rc, out, err, raw = run_runner(upload(local, "reset_boundary"), name)
        (evidence / "reset_boundary.jsonl").write_text(raw or "", encoding="utf-8", newline="\n")
        events = [json.loads(line) for line in (raw or "").splitlines() if line.strip()]
        boots = [e for e in events if e["event"] == "boot"]
        reference = expect["reference"]
        rows = []
        for boot in boots:
            words = [w for _, w in boot["entries"]]
            got = records(words, classes)
            rows.append({"boot": boot["boot"], "hops": len(got), "first_hop": got[0][0] if got else None,
                         "matches_reference_from_hop_0": got == [(h, reference[h][0], reference[h][1])
                                                                 for h in range(READ_HOPS)],
                         # OUT_COUNT counts the words the firmware wrote in this boot (read or not). It must lie
                         # between the words read and what the consumed input can have produced in this boot alone;
                         # a counter carried over from the previous boot would exceed that bound.
                         "out_count": boot["count"], "words_read": len(words),
                         "count_covers_this_boot_only": len(words) <= boot["count"]
                                                         <= (boot["consumed"] // (hop // 4)) * (classes + 2),
                         "consumed_words": boot["consumed"], "pushed_words": boot["pushed"],
                         "unread_record_at_reset": boot["count"] > len(words)
                                                   and boot["consumed"] > (READ_HOPS + 1) * hop // 4,
                         "status": f"{boot['status']:08x}"})
        ok = (rc == 0 and [r["boot"] for r in rows] == [0, 1] and events[0].get("files_sha256") == files
              and all(r["matches_reference_from_hop_0"] and r["count_covers_this_boot_only"]
                      and r["unread_record_at_reset"] for r in rows))
        report["controls"]["reset_boundary"] = {"runner_exit": rc, "results_read": results, "boots": rows,
                                                "verdict": "PASS" if ok else "FAIL", "after": normal("reset")}
        # 2. lock contention (SDK07)
        case, mode, rtl, inputs, results, expect = sdk
        local = scratch / "lock_contention"
        files = bundle(local, mode, rtl, inputs, results)
        name = f"{run_id}-lock.jsonl"
        folder = upload(local, "lock")
        holder = f"(flock -n {LOCK} sleep 20 &) ; sleep 2; flock -n {LOCK} true && echo lock_free || echo lock_held; "
        rc, out, err, raw = run_runner(folder, name, prefix=holder)
        (evidence / "lock_contention.stdout").write_text(out, encoding="utf-8", newline="\n")
        remote("sleep 20")                                     # let the holder release the lock
        ok = ("lock_held" in out and rc == 2 and BUSY_MESSAGE in out and raw is None)
        report["controls"]["lock_contention"] = {"lock_held_by_other": "lock_held" in out, "runner_exit": rc,
                                                 "receipt_created": raw is not None,
                                                 "verdict": "PASS" if ok else "FAIL", "after": normal("lock")}
        # 3. deadline (SDK07)
        local = scratch / "deadline"
        files = bundle(local, mode, rtl, inputs, results + 1)
        name = f"{run_id}-deadline.jsonl"
        rc, out, err, raw = run_runner(upload(local, "deadline"), name, timeout=600)
        (evidence / "deadline.jsonl").write_text(raw or "", encoding="utf-8", newline="\n")
        events = [json.loads(line) for line in (raw or "").splitlines() if line.strip()]
        kinds = [e["event"] for e in events]
        end = events[-1] if events else {}
        identity = next((e for e in events if e["event"] == "identity"), {})
        ok = (rc == 1 and kinds == ["begin", "identity", "end"] and end.get("ok") is False
              and str(end.get("error", "")).startswith(f"deadline after {results} results")
              and [identity.get("id"), identity.get("candidate"), identity.get("params")] == [0xF2B00100, 4, 0x90083128]
              and events[0].get("files_sha256") == files)
        report["controls"]["deadline"] = {"runner_exit": rc, "events": kinds, "end": end,
                                          "verdict": "PASS" if ok else "FAIL", "after": normal("deadline")}
        for label, item in report["controls"].items():
            if item["verdict"] != "PASS" or item["after"]["verdict"] != "PASS":
                failures.append(label)
        if failures:
            raise ValueError(f"controls failed: {failures}")
        report["exit"] = 0
    except (OSError, ValueError, KeyError, IndexError, subprocess.SubprocessError) as error:
        report["error"] = str(error)
    report["files_sha256"] = {p.name: sha(p.read_bytes()) for p in sorted(evidence.iterdir()) if p.is_file()}
    (evidence / "receipt.json").write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(run_id, report["exit"], report.get("error", ""))
    return report["exit"]


if __name__ == "__main__":
    raise SystemExit(main())
