"""Prepare and record the owner's board attestation (ADR 0047).

  draft   writes FORM.md for the owner and answers.json with every answer empty
  record  checks the completed answers.json and the board's device record, writes the owner record under evidence/ and
          contracts/board_attestation.lock.json

The owner answers in chat or in the file; whoever runs `record` copies the answers literally and never supplies one.
"""
import argparse
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import re
import shutil
import sys
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fv import ROOT, read_json, sha  # noqa: E402

sys.path.insert(0, str(ROOT / "packages/fault-lab"))
from board_attestation import FORMAT, LOCK, answers_issue, format_sha256, physical_runs, reviewed_runs  # noqa: E402
from release_check import audit, ledger_rows, locked_requirements, verified_receipt  # noqa: E402

DEVICE_COMMANDS = ("hostname; cat /sys/class/net/eth0/address; cat /sys/block/mmcblk0/device/cid; uname -r")
FORMAT_APPROVAL = "owner-approval-20261222-attestation-format"
TARGETS = {"fv2-pynq-k4_75": "2.0 預設目標 k4_75", "fv2-pynq-h2t-k4_62": "2.0 第二個目標 h2t"}
HANDOFF = "交接文件沒有你的原話；當時每次執行都要輸入板子密碼"
ADR24 = "同一天依你的授權執行（ADR 0024）"
# The receipt's own text -> (day, when the receipt has only the audit's time; what ran; what the records say about
# consent, when the receipt itself does not). Sources: docs/coordination/BOARD_HANDOFF.md, ADR 0024, the owner's G8
# witness record of 2026-12-10 and `operator` in the hardware's G10 meta.json (76ef32f). An unknown text is shown as is.
KNOWN = {
    "Frozen G8 K4_75 speech, independent host recompute of recorded physical output":
        ("2026-12-05", "G8 語音：12,000 個視窗，加 30 分鐘壓力測試（硬體端的執行，這邊重算）", "你在 2026-12-10 確認過這一次"),
    "G10 primary cell on PYNQ-Z2 K4_50: independent recompute of recorded physical output and timing":
        (None, "G10 語音：B10、B7、B6 三種設定（硬體端的執行，這邊重算）", "硬體紀錄寫操作者是你本人"),
    "hardware ADR-0037 G10b on PYNQ-Z2 K4_50: paired B10/B7/B6 (30 fold-10 units, ecg5_flat, hop 32) and G10b-X "
    "(all 2,198 fold-10 records, B10, 11 batches of 200)":
        (None, "G10b 心電圖：B10、B7、B6 配對，加全部 2,198 筆紀錄", None),
    "Scenario A SDK ROM, AXI load, verify halt cause and PSTAT":
        (None, "情境 A：SDK 韌體開機兩次", "交接文件寫你核准過"),
    "Scenario A SDK ROM with K4 result FIFO": (None, "情境 A：會回傳結果的韌體開機兩次", "交接文件寫你核准過"),
    "Scenario B frozen Paderborn GAP FIFO": (None, "情境 B：軸承模型開機兩次", HANDOFF),
    "Scenario B frozen speech flat FIFO": (None, "情境 B：語音模型開機兩次", HANDOFF),
    "Scenario C cooperative inference and non-AI monitor": (None, "情境 C：兩個模型和非 AI 工作輪流跑", HANDOFF),
    "Scenario C cross-engine conflict and recovery": (None, "情境 C：引擎衝突後復原", HANDOFF),
    "installed fv2.bit altered by the owner (one byte appended)":
        (None, "故意放一份被改過的 bitstream，確認會拒絕執行", "bitstream 是你改的；" + ADR24),
    "bitstream": (None, "故意在 bitstream 後面加一個位元組，確認會拒絕執行", None),
    "reset_boundary, lock_contention, deadline": (None, "控制測試：重置、鎖被占用、逾時", None),
}
# Board sessions whose receipts do not quote the owner: start of the run's UTC time -> the owner's words in chat.
SESSIONS = {"20261223T10": "同意上板", "20261223T11": "同意上板"}                              # ADR 0058


def ledger(root, spec):
    rows = ledger_rows(root / "docs/acceptance/ACCEPTANCE.csv", locked_requirements(spec.read_bytes()))
    result, receipts = audit(rows, root / "evidence", sha, read_json)
    if result.get("missing_raw_evidence"):
        raise ValueError(f"missing raw evidence: {result['missing_raw_evidence']}")
    return rows, receipts


def describe(run, receipt):
    """Taiwan time, content and recorded consent of a board run, as its receipt states them."""
    label = receipt.get("scope") or receipt.get("control") or ", ".join(receipt.get("controls", {})) or run
    day, what, consent = KNOWN.get(label, (None, label, None))
    if "cases" in receipt:
        failed = [name for name, case in receipt["cases"].items() if case["verdict"] != "PASS"]
        names = f"（{'、'.join(receipt['cases'])}）" if len(receipt["cases"]) == 1 else ""
        what = f"{TARGETS.get(receipt['target'], receipt['target'])}：{len(receipt['cases'])} 個案例{names}"
        what += f"，其中 {'、'.join(failed)} 當時判為失敗" if failed else ""
    if day is None:
        stamp = re.search(r"\d{8}T\d{6}", receipt.get("run_folder", run))
        moment = (datetime.strptime(stamp[0] + "+0000", "%Y%m%dT%H%M%S%z") if stamp
                  else datetime.fromisoformat(receipt["recorded_utc"]))
        day = moment.astimezone(timezone(timedelta(hours=8))).strftime("%Y-%m-%d %H:%M")
    stated = receipt.get("authorization") or receipt.get("owner_approval") or ""
    quotes = [part.strip() for part in re.split(r"[():;,]", stated) if re.search(r"[\u4e00-\u9fff]", part)]
    if quotes:
        consent = "你說過" + "".join(f"「{quote}」" for quote in quotes)
    agreed = next((words for start, words in SESSIONS.items() if f"-{start}" in run), None)
    if agreed:
        consent = f"你說過「{agreed}」"
    board = receipt.get("board")
    if receipt.get("transport") or (isinstance(board, dict) and board.get("transport")):
        consent = (consent + "；" if consent else "") + "你開了板子的 root 終端機"
    return day, what, consent or "沒有記錄，請自己回想"


def board_runs(root, rows, receipts):
    """The listed receipts, one entry per run on the board: a later audit of the same raw record is not another run."""
    audited = {run_id: receipt for (run_id, _), receipt in receipts.items()}
    listed = {}
    for run, digest in physical_runs(receipts).items():
        receipt = verified_receipt(root / "evidence", run, digest, sha, read_json)
        same = receipt.get("files_sha256", {}).get("physical.jsonl") or receipt.get("run_folder") or run
        entry = listed.setdefault(same, {"text": describe(run, receipt), "receipts": [], "rows": []})
        entry["receipts"].append(run)
        entry["rows"] += [row["id"] for row in rows if row["id"] not in entry["rows"] and any(
            cited in (run, receipt.get("ecosystem_audit")) or run in reviewed_runs(audited.get(cited, {}))
            for cited in row["evidence_ids"].split())]
    return sorted(listed.values(), key=lambda entry: entry["text"][0])


def draft(root, spec, out):
    rows, receipts = ledger(root, spec)
    runs = physical_runs(receipts)
    listed = board_runs(root, rows, receipts)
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
              f"## 這份表涵蓋的實板執行（{len(listed)} 次，{len(runs)} 份收據）", "",
              "日期是台灣時間，取自主機或收據。板子的時鐘慢了兩個多月，所以原始檔裡寫的是 9 月中到 10 月初。"
              "同一次執行後來再審核一次，會有兩份收據。", "",
              "| # | 日期 | 跑了什麼 | 紀錄怎麼寫你的同意 | 用在哪些驗收列 | 收據 |", "|---|---|---|---|---|---|"]
    lines += [f"| {i} | {' | '.join(entry['text'])} | {'、'.join(entry['rows'])} | "
              f"{'<br>'.join(f'`{run}`' for run in entry['receipts'])} |" for i, entry in enumerate(listed, 1)]
    (out / "FORM.md").write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    return listed, runs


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
    two.add_argument("--format-approval", default=FORMAT_APPROVAL,
                     help="run ID of the owner's approval of the format (default: %(default)s)")
    args = cli.parse_args()
    if args.action == "draft":
        listed, runs = draft(args.root, args.spec, args.out)
        print(f"{len(listed)} board runs in {len(runs)} receipts; wrote {args.out}")
    else:
        print(record(args.root, args.spec, args.folder, args.device_file, args.format_approval))


if __name__ == "__main__":
    main()
