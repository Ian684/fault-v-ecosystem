"""Read the FIFO tick stamps and terminal counters of an archived K4_75 run."""
from hashlib import sha256
import json
from struct import pack
from zlib import crc32


def verified_bytes(path, digest, limit=65536):
    with path.open("rb") as stream:
        raw = stream.read(limit + 1)
    if not raw or len(raw) > limit or sha256(raw).hexdigest() != digest:
        raise ValueError("K4 capture size or digest mismatch")
    return raw


def summarize_k4(receipt_path, receipt_digest):
    receipt = json.loads(verified_bytes(receipt_path, receipt_digest))
    raw_digest = receipt["files_sha256"]["physical.jsonl"]
    raw = verified_bytes(receipt_path.parent / "physical.jsonl", raw_digest)
    events = [json.loads(line) for line in raw.splitlines()]
    if (type(receipt["exit"]) is not int or receipt["exit"] != 0 or receipt["evidence_level"] != "BOARD_MEASURED"
            or [row["event"] for row in events] != ["begin", "identity", "fifo", "boot", "fifo", "boot", "end"]
            or events[1] != receipt["board"] or events[-1]["ok"] is not True
            or [events[2], events[4]] != receipt["fifo"] or [events[3], events[5]] != receipt["boots"]):
        raise ValueError("K4 board receipt does not match the captured FIFO and boot records")
    board = events[1]
    if (board["id"], board["candidate"]) != (0xF2B00100, 4) or not 76.87 < board["clock_mhz"] < 76.98:
        raise ValueError("unsupported K4 board identity or measured clock")
    intervals = []
    for index, (sample, boot) in enumerate(zip(receipt["fifo"], receipt["boots"], strict=True)):
        if (sample["boot"], boot["boot"], boot["status"], boot["pstat"]) != (index, index, 0x00090109, 1):
            raise ValueError("unexpected K4 boot index or terminal status")
        if not sample["entries"] or any(len(entry) != 2 for entry in sample["entries"]):
            raise ValueError("K4 FIFO capture must contain tick and word pairs")
        ticks, words = zip(*sample["entries"], strict=True)
        if (not all(type(word) is int and 0 <= word <= 0xFFFFFFFF for word in (*ticks, *words))
                or any(a >= b for a, b in zip(ticks, ticks[1:]))
                or crc32(pack(f"<{len(words)}I", *words)) != sample["crc"]):
            raise ValueError("K4 FIFO ticks, words or CRC are invalid")
        intervals.append({"boot": index, "first_fifo_tick": ticks[0], "last_fifo_tick": ticks[-1],
                          "fifo_tick_span": ticks[-1] - ticks[0], "fifo_words": len(words)})
    return {**{key: receipt[key] for key in ("run_id", "evidence_level", "board", "boots", "fifo")},
            "rom_sha256": events[0]["hashes"]["sdk.hex"], "raw_log_sha256": raw_digest,
            "profile": intervals, "physical_single_step": False,
            "cpi": None, "mac_active_utilization": None,
            "scope": "FIFO tick span from first to last emitted word; capture contains no retirement or MAC activity"}
