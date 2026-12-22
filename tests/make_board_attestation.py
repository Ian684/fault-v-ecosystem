"""Prepare and record the owner's board attestation (ADR 0047).

  draft   writes FORM.md for the owner and answers.json with every answer empty
  record  checks the completed answers.json and the board's device record, writes the owner record under evidence/ and
          contracts/board_attestation.lock.json

The owner answers in chat or in the file; whoever runs `record` copies the answers literally and never supplies one.
"""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import shutil
import sys
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fv import ROOT, read_json, sha  # noqa: E402

sys.path.insert(0, str(ROOT / "packages/fault-lab"))
from board_attestation import FORMAT, LOCK, answers_issue, format_sha256, physical_runs  # noqa: E402
from release_check import audit, ledger_rows, locked_requirements, verified_receipt  # noqa: E402

DEVICE_COMMANDS = ("hostname; cat /sys/class/net/eth0/address; cat /sys/block/mmcblk0/device/cid; uname -r")


def ledger(root, spec):
    rows = ledger_rows(root / "docs/acceptance/ACCEPTANCE.csv", locked_requirements(spec.read_bytes()))
    result, receipts = audit(rows, root / "evidence", sha, read_json)
    if result.get("missing_raw_evidence"):
        raise ValueError(f"missing raw evidence: {result['missing_raw_evidence']}")
    return rows, receipts


def draft(root, spec, out):
    rows, receipts = ledger(root, spec)
    runs = physical_runs(receipts)
    cited = {run: [r["id"] for r in rows if run in r["evidence_ids"].split()] for run in runs}
    out.mkdir(parents=True)
    answers = {"format": FORMAT["format"], "format_sha256": format_sha256(), "runs": runs,
               "answers": {name: None for name in FORMAT["questions"]}, "owner_statement": "", "channel": "",
               "device_record": {**{field: "" for field in FORMAT["device_fields"]}, "raw_file": ""}}
    (out / "answers.json").write_text(json.dumps(answers, ensure_ascii=False, indent=2) + "\n", encoding="utf-8",
                                      newline="\n")
    lines = ["# 實板見證表", "", f"格式 `{FORMAT['format']}`，雜湊 `{format_sha256()}`。每一題都要由 owner 本人回答。", "",
             "## 要確認的事", ""]
    lines += [f"{i}. {text}　是／否" for i, text in enumerate(FORMAT["questions"].values(), 1)]
    lines += ["", "另外請用自己的話寫一句陳述（不可留空）。", "", "## 設備紀錄", "",
              "在板子的終端機執行下面這行，把整個輸出（或截圖）存成檔案：", "", "```sh", DEVICE_COMMANDS, "```", "",
              f"## 這份表涵蓋的實板執行（{len(runs)} 筆）", "", "| 執行 | 驗收列 |", "|---|---|"]
    lines += [f"| `{run}` | {'、'.join(ids)} |" for run, ids in cited.items()]
    (out / "FORM.md").write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    return runs


def record(root, spec, folder, device_file, approval_run):
    _, receipts = ledger(root, spec)
    given = read_json((folder / "answers.json").read_bytes())
    approval_path = root / "evidence" / approval_run / "receipt.json"
    approval_sha = sha(approval_path.read_bytes())
    approval = verified_receipt(root / "evidence", approval_run, approval_sha, sha, read_json)
    if approval.get("evidence_level") != "OWNER_RECORD" or approval.get("approves_format_sha256") != format_sha256():
        raise ValueError("the owner has not approved this attestation format")
    now = datetime.now(timezone.utc)
    run = now.strftime("owner-board-attestation-%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    raw = device_file.read_bytes()
    name = "device-record" + device_file.suffix
    receipt = {"run_id": run, "exit": 0, "evidence_level": "OWNER_RECORD", "recorded_utc": now.isoformat(),
               "spec": "16.3 human witness and device record beyond SHA-256",
               **{key: given[key] for key in ("format", "format_sha256", "runs", "answers", "owner_statement", "channel")},
               "device_record": {**given["device_record"], "raw_file": name}, "files_sha256": {name: sha(raw)}}
    issue = answers_issue(receipt, physical_runs(receipts))
    if issue:
        raise ValueError(f"the attestation is not complete: {issue}")
    target = root / "evidence" / run
    target.mkdir()
    shutil.copyfile(device_file, target / name)
    encoded = (json.dumps(receipt, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    (target / "receipt.json").write_bytes(encoded)
    lock = {"decision_record": "docs/adr/0047-board-attestation.md",
            "format_approval": {"run_id": approval_run, "sha256": approval_sha},
            "attestation": {"run_id": run, "sha256": sha(encoded)}}
    (root / LOCK).write_text(json.dumps(lock, indent=2) + "\n", encoding="utf-8", newline="\n")
    return run


def main():
    cli = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    cli.add_argument("--spec", type=Path, required=True)
    cli.add_argument("--root", type=Path, default=ROOT, help="another checkout, for rehearsals")
    actions = cli.add_subparsers(dest="action", required=True)
    one = actions.add_parser("draft")
    one.add_argument("--out", type=Path, required=True)
    two = actions.add_parser("record")
    two.add_argument("--folder", type=Path, required=True)
    two.add_argument("--device-file", type=Path, required=True)
    two.add_argument("--format-approval", required=True, help="run ID of the owner's approval of the format")
    args = cli.parse_args()
    if args.action == "draft":
        print(f"{len(draft(args.root, args.spec, args.out))} physical runs; wrote {args.out}")
    else:
        print(record(args.root, args.spec, args.folder, args.device_file, args.format_approval))


if __name__ == "__main__":
    main()
