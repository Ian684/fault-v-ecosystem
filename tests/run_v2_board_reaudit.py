"""Offline re-audit of the archived 2.0 board receipts with the bundle-bound audit (REL02 delta review D4).

For every case in each board receipt it:
- rebuilds the bundle from the RTL-verified inputs and requires the same hashes as the receipt and as the
  board's own JSONL `begin` record (the board ran exactly the bundle that was audited);
- for SDK and every NN case, rebuilds the load list with the public CLI (`fv v2 build` / `fv v2 compile`) and
  requires it to equal the bundle's load list (the program is the compiler's output, not a replay image);
- re-judges the raw JSONL with the strict audit: bundle hashes, mode and counts, boots 0 and 1, pushed = consumed
  = inputs, OUT_COUNT and OUT_CRC equal to the words read, no error status, and the independent reference.
Controls: a different bundle hash, a renumbered boot, a short push, a wrong CRC and an extra output word must
all fail. No board access. Usage: python tests/run_v2_board_reaudit.py [--extra-run RUN_ID ...]
"""
import argparse
import copy
import re
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))
import run_v2_board as board  # noqa: E402
from run_v2_nn import CASES as NN_CASES, MODELS, ONNX  # noqa: E402

RECEIPTS = {"k7-v2-board-20261210T114342Z-2d1e9a06": "b74aa3072788813d3dc5d4b13a42d67fe3e5c85aefaa5863d8493eab05da240f",
            "k7-v2-board-20261210T115444Z-447ef5c5": "7a904dbe56e57b828c6d4177b6ecc2646e353df2a3506de5b0b0fbdb88bbee14",
            "k7-v2-board-20261211T011249Z-6a1dfc76": "7d5229e384aebb4035b92097d4984558dc2f63b310d8062517e98f97bfb4290a",
            # 2026-12-13 session: the 16 standard cases pass; its os_seq record failed only on the old pstat rule
            # and is re-audited from the rerun below instead.
            "k7-v2-board-20261213T132314Z-d81702d1": "7468c7c7d9946df1051990c74ece9bd14bcefef8febaaf4537c9e00fb15c7a39"}
# Guarded FaultOS sequencer HAL on the board (OS03), rerun after the pstat expectation fix.
OS_SEQ_RECEIPTS = {"k7-v2-board-20261213T132744Z-404e3776": "cb029d50e5580915c59e95d7873f5bbdcd40746c472f8420cd880b57f426b16e"}
SDK_SOURCE = ROOT / "examples/v2-zmmul/main.c"
NN_EVIDENCE = "k7-v2-nn-20261210T144949Z-8bcd8c50"


def sha(data):
    return sha256(data).hexdigest()


def cli_load_list(case, scratch):
    """The load list the public CLI produces for this case, or None for cases the CLI does not build (OS)."""
    out = scratch / f"cli-{case}"
    if case == "sdk":
        command = ["v2", "build", str(SDK_SOURCE)]
    elif case in board.OS_CASES:
        return None
    else:
        _, name, kind, hops = next(item for item in NN_CASES if item[0] == case)
        command = ["v2", "compile", str(ONNX / name / "model.onnx"), "--hop", str(MODELS[name][0]),
                   "--variant", "state" if kind == "full_scale" else kind, "--hops", str(hops)]
    subprocess.run([sys.executable, "-B", str(ROOT / "fv.py"), *command, "--output-dir", str(out),
                    "--target", board.TARGET], cwd=ROOT, check=True, capture_output=True, timeout=900)
    return (out / "load.hex").read_bytes()


def extra_receipts(ids, target):
    extra = {}
    for run in ids:
        if (not re.fullmatch(r"k7-v2-board-[0-9]{8}T[0-9]{6}Z-[0-9a-f]{8}", run)
                or run in RECEIPTS or run in OS_SEQ_RECEIPTS or run in extra):
            raise ValueError(f"invalid or duplicate board run: {run}")
        folder = ROOT / "evidence" / run
        raw = (folder / "receipt.json").read_bytes()
        record = json.loads(raw)
        if (record["run_id"] != run or record["exit"] != 0 or record["target"] != board.TARGET
                or record["evidence_level"] != "BOARD_MEASURED"
                or record["hardware_commit"] != target["hardware_commit"]
                or record["contract_sha256"] != target["contract_sha256"]
                or record["board"]["runner_sha256"] != board.RUNNER_SHA256
                or set(record["cases"]) != set(board.DEFAULT_CASES)):
            raise ValueError(f"{run}: expected a complete passing board run")
        for case in board.DEFAULT_CASES:
            filename = f"{case}.jsonl"
            if sha((folder / filename).read_bytes()) != record["files_sha256"][filename]:
                raise ValueError(f"{run}: {filename} hash differs")
        extra[run] = sha(raw)
    return extra


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--extra-run", action="append", default=[], help="additional full board run ID (repeatable)")
    args = cli.parse_args()
    run_id = datetime.now(timezone.utc).strftime("k7-v2-board-reaudit-%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    evidence = ROOT / "evidence" / run_id
    evidence.mkdir()
    report = {"run_id": run_id, "exit": 1, "evidence_level": "BOARD_RECORD_REVIEW", "target": board.TARGET,
              "scope": "offline bundle-bound re-audit of archived 2.0 board JSONL (REL02 delta D4)",
              "receipts": {}, "cli_rebuild": {}, "controls": {}}
    lock = json.loads((ROOT / "contracts/target.lock.json").read_bytes())
    entry = next(item for item in lock["v2_targets"] if item["id"] == board.TARGET)
    report.update(contract_sha256=entry["contract_sha256"], hardware_commit=entry["hardware_commit"])
    failures = []
    try:
        extra = extra_receipts(args.extra_run, entry)
        (ROOT / ".tooling").mkdir(exist_ok=True)
        plan = {case: rest for case, *rest in board.plan(type("A", (), {"cases": ["sdk", *(c for c, *_ in NN_CASES),
                                                                                *board.OS_CASES]})())}
        with tempfile.TemporaryDirectory(dir=ROOT / ".tooling") as temp:
            scratch = Path(temp)
            bundles = {}
            rtl_nn = json.loads((ROOT / "evidence" / NN_EVIDENCE / "receipt.json").read_bytes())
            if rtl_nn["exit"] != 0:
                raise ValueError("the RTL NN receipt did not pass")
            report["rtl_nn_receipt"] = NN_EVIDENCE
            for case, (mode, rtl, inputs, results, expect) in plan.items():
                if case in rtl_nn["models"]:
                    # REL02 delta D10: NN bundles come from the committed RTL evidence, and must hash as that
                    # RTL run recorded, so the board run is tied to what the RTL simulated (clean checkout).
                    rtl = ROOT / "evidence" / NN_EVIDENCE / case
                files = board.bundle(scratch / "bundle" / case, mode, rtl, inputs, results)
                if case in rtl_nn["models"] and (files["load.hex"], files["stream.bin"]) != (
                        rtl_nn["models"][case]["load_sha256"], rtl_nn["models"][case]["stream_sha256"]):
                    failures.append(f"{case}: bundle differs from the RTL receipt's load/stream hashes")
                cli = cli_load_list(case, scratch)
                same = None if cli is None else cli == (scratch / "bundle" / case / "load.hex").read_bytes()
                report["cli_rebuild"][case] = same
                if same is False:
                    failures.append(f"{case}: CLI load list differs")
                bundles[case] = files
            for run, digest in (RECEIPTS | extra).items():
                folder = ROOT / "evidence" / run
                raw = (folder / "receipt.json").read_bytes()
                if sha(raw) != digest:
                    raise ValueError(f"{run}: receipt hash differs")
                archived = json.loads(raw)
                verdicts = {}
                for case, (mode, rtl, inputs, results, expect) in plan.items():
                    events = [json.loads(line) for line in (folder / f"{case}.jsonl").read_text().splitlines() if line]
                    kind = "sdk" if case == "sdk" else "os" if case in board.OS_CASES else "nn"
                    if archived["cases"][case]["bundle_sha256"] != bundles[case]:
                        failures.append(f"{run}/{case}: archived bundle hashes differ from the rebuilt bundle")
                    found = board.audit(kind, case, events, expect, bundles[case], inputs, mode)
                    verdicts[case] = {"verdict": found["verdict"], "bundle_bound": found["bundle_bound"],
                                      "boots": [{k: b[k] for k in ("boot", "verdict", "counters_agree")} for b in found["boots"]]}
                    if found["verdict"] != "PASS":
                        failures.append(f"{run}/{case}: strict audit failed")
                report["receipts"][run] = {"receipt_sha256": digest, "cases": verdicts}
            seq_plan = {case: rest for case, *rest in board.plan(type("A", (), {"cases": ["os_seq"]})())}
            mode, rtl, inputs, results, expect = seq_plan["os_seq"]
            seq_files = board.bundle(scratch / "bundle" / "os_seq", mode, rtl, inputs, results)
            for run, digest in (OS_SEQ_RECEIPTS | extra).items():
                folder = ROOT / "evidence" / run
                raw = (folder / "receipt.json").read_bytes()
                if sha(raw) != digest:
                    raise ValueError(f"{run}: receipt hash differs")
                if json.loads(raw)["cases"]["os_seq"]["bundle_sha256"] != seq_files:
                    failures.append(f"{run}/os_seq: archived bundle hashes differ from the rebuilt bundle")
                events = [json.loads(line) for line in (folder / "os_seq.jsonl").read_text().splitlines() if line]
                found = board.audit("os", "os_seq", events, expect, seq_files, inputs, mode)
                report["receipts"].setdefault(run, {"receipt_sha256": digest, "cases": {}})["cases"]["os_seq"] = {
                    "verdict": found["verdict"], "bundle_bound": found["bundle_bound"],
                    "boots": [{k: b[k] for k in ("boot", "verdict", "counters_agree")} for b in found["boots"]]}
                if found["verdict"] != "PASS":
                    failures.append(f"{run}/os_seq: strict audit failed")
                if run in extra:
                    continue  # controls below use the pinned HAL record
                # The same record must fail if one HAL word or the halt cause is altered.
                for label, change in (("os_seq one word flipped", lambda e: [x for x in e if x["event"] == "boot"][0]["entries"][5].__setitem__(1, [x for x in e if x["event"] == "boot"][0]["entries"][5][1] ^ 1)),
                                      ("os_seq wrong pstat", lambda e: [x for x in e if x["event"] == "boot"][1].__setitem__("pstat", 1))):
                    bad = copy.deepcopy(events)
                    change(bad)
                    verdict = board.audit("os", "os_seq", bad, expect, seq_files, inputs, mode)["verdict"]
                    report["controls"][label] = {"expected": "FAIL", "verdict": verdict}
                    if verdict != "FAIL":
                        failures.append(f"control {label}: {verdict}")
            # Controls on one real record: each alteration must be rejected by the strict audit.
            mode, rtl, inputs, results, expect = plan["pu3_gap"]
            events = [json.loads(line) for line in (ROOT / "evidence" / next(iter(RECEIPTS)) / "pu3_gap.jsonl")
                      .read_text().splitlines() if line]

            def altered(change):
                copied = copy.deepcopy(events)
                change(copied)
                return copied

            def boot(e, i):
                return [x for x in e if x["event"] == "boot"][i]

            controls = {
                "untouched": (events, bundles["pu3_gap"], "PASS"),
                "other bundle hash": (events, {**bundles["pu3_gap"], "load.hex": "0" * 64}, "FAIL"),
                "boot renumbered": (altered(lambda e: boot(e, 1).__setitem__("boot", 0)), bundles["pu3_gap"], "FAIL"),
                "short push": (altered(lambda e: boot(e, 0).__setitem__("pushed", len(inputs) - 1)), bundles["pu3_gap"], "FAIL"),
                "wrong CRC": (altered(lambda e: boot(e, 0).__setitem__("crc", boot(e, 0)["crc"] ^ 1)), bundles["pu3_gap"], "FAIL"),
                "extra word": (altered(lambda e: boot(e, 1)["entries"].append([10 ** 9, 0])), bundles["pu3_gap"], "FAIL"),
                "error status": (altered(lambda e: boot(e, 0).__setitem__("status", boot(e, 0)["status"] | 0x80)), bundles["pu3_gap"], "FAIL"),
            }
            for name, (record, files, wanted) in controls.items():
                verdict = board.audit("nn", "pu3_gap", record, expect, files, inputs, mode)["verdict"]
                report["controls"][name] = {"expected": wanted, "verdict": verdict}
                if verdict != wanted:
                    failures.append(f"control {name}: {verdict}")
        if failures:
            raise ValueError("; ".join(failures))
        report["exit"] = 0
    except (OSError, ValueError, KeyError, TypeError, IndexError, subprocess.SubprocessError) as error:
        report["error"] = str(error)
    (evidence / "receipt.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(run_id, report["exit"], report.get("error", ""))
    return report["exit"]


if __name__ == "__main__":
    raise SystemExit(main())
