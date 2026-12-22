"""The owner's witness record for the physical runs that the release relies on (ADR 0047).

A hash cannot show that a run happened on a real board (specification §16.3). contracts/board_attestation.lock.json
therefore names two owner records: one that approves this format (FORMAT, by hash) and one that answers it. release-check
clears its `board` input only when both records verify, every question is answered yes, and every physical run that the
ledger relies on is listed with its receipt hash. Relying on a new run later makes the attestation outdated.

Software cannot prove who answered. tests/make_board_attestation.py therefore never fills in an answer or a statement.
"""
from hashlib import sha256
import json
import re

FORMAT = {
    "format": "fv-board-attestation/1",
    "questions": {
        "own_board": "清單上的每一次實板執行，都是在我本人的 PYNQ-Z2 上跑的。",
        "consented": "每一次執行都是我自己操作，或是我事先同意的。",
        "untouched": "我沒有更改執行後的原始紀錄，也沒有要求別人更改。",
        "device_record": "附上的設備紀錄，是我現在從這塊板子讀出來的。",
        "limits": "我知道設備紀錄只能識別現在這塊板子；過去的執行是不是這塊板子，靠的是我的陳述。",
    },
    "device_fields": ["hostname", "eth0_mac", "sd_cid", "kernel"],
}
LOCK = "contracts/board_attestation.lock.json"
MEASURED = {"BOARD", "BOARD_MEASURED"}


def format_sha256():
    return sha256(json.dumps(FORMAT, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()


def reviewed_runs(receipt):
    """{run_id: receipt sha256} of the archived board runs that a re-audit read."""
    if receipt.get("evidence_level") != "BOARD_RECORD_REVIEW":
        return {}
    return {run: entry["receipt_sha256"] for run, entry in receipt.get("receipts", {}).items()}


def physical_runs(receipts):
    """{run_id: receipt sha256} of the board runs behind the cited receipts: runs cited directly, the hardware project's
    own G8 and G10 runs through the ecosystem's audit of them (which names the board), and archived runs that a cited
    re-audit read."""
    runs = {run: digest for (run, digest), receipt in receipts.items()
            if receipt.get("evidence_level") in MEASURED
            or (receipt.get("evidence_level") == "BOARD_RECORD_REVIEW" and receipt.get("board"))}
    for receipt in receipts.values():
        for run, digest in reviewed_runs(receipt).items():
            if runs.setdefault(run, digest) != digest:
                raise ValueError(f"a cited re-audit read another version of {run}")
    return dict(sorted(runs.items()))


def answers_issue(record, needed):
    """None when the owner's record is complete for the needed runs; otherwise a blocker code."""
    device = record.get("device_record")
    if (record.get("evidence_level") != "OWNER_RECORD" or record.get("format_sha256") != format_sha256()
            or record.get("exit") != 0
            or record.get("answers") != {name: True for name in FORMAT["questions"]}
            or any(value is not True for value in record["answers"].values())
            or not isinstance(record.get("owner_statement"), str) or not record["owner_statement"].strip()
            or not isinstance(record.get("channel"), str) or not record["channel"].strip()
            or not isinstance(device, dict)
            or any(not isinstance(device.get(field), str) or not device[field].strip()
                   for field in FORMAT["device_fields"])
            or device.get("raw_file") not in record.get("files_sha256", {})
            or not isinstance(record.get("runs"), dict)):
        return "PHYSICAL_ATTESTATION_INVALID"
    if any(record["runs"].get(run) != digest for run, digest in needed.items()):
        return "PHYSICAL_ATTESTATION_OUTDATED"
    return None


def attestation_issue(root, receipts, sha, read_json, verified_receipt):
    path = root / LOCK
    if not path.is_file():
        return "PHYSICAL_ATTESTATION_REQUIRED"
    try:
        lock = read_json(path.read_bytes())
        approval, answered = (
            verified_receipt(root / "evidence", lock[part]["run_id"], lock[part]["sha256"], sha, read_json)
            for part in ("format_approval", "attestation"))
    except (OSError, ValueError, KeyError, TypeError):
        return "PHYSICAL_ATTESTATION_INVALID"
    if (approval.get("evidence_level") != "OWNER_RECORD" or approval.get("exit") != 0
            or approval.get("approves_format_sha256") != format_sha256()
            or not re.fullmatch(r"[0-9a-f]{64}", lock["attestation"]["sha256"])):
        return "PHYSICAL_ATTESTATION_INVALID"
    needed = physical_runs(receipts)
    try:
        for run, digest in needed.items():
            if (run, digest) not in receipts:   # the ledger audit has checked the directly cited runs only
                verified_receipt(root / "evidence", run, digest, sha, read_json)
    except (OSError, ValueError, KeyError):
        return "PHYSICAL_ATTESTATION_INVALID"
    return answers_issue(answered, needed)
