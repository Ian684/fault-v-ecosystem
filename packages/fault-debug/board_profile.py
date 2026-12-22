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


def hop_intervals(entries, record_words):
    """Cycle stamps of each hop record's first word and the intervals between consecutive hops."""
    stamps = [entries[i][0] for i in range(0, len(entries), record_words)]
    gaps = sorted(b - a for a, b in zip(stamps, stamps[1:]))
    if not gaps:
        return {"hops": len(stamps), "cycles_per_hop": None}
    return {"hops": len(stamps), "cycles_per_hop": {"min": gaps[0], "median": gaps[len(gaps) // 2], "max": gaps[-1]}}


def summarize_v2(receipt_path, receipt_digest, locked_target, rtl_root=None):
    """Offline profile of a 2.0 board receipt: OUT_TS cycle stamps per hop, per boot.

    locked_target gives the locked registry entry and manifest of a target; every case must have run on the bitstream,
    registers and clock that the manifest names. Only what the board capture holds is reported: output stamps, counts
    and CRC. There is no retirement or MAC activity in the capture, so CPI and MAC utilisation are None, and physical
    single-step is not supported. With rtl_root (the RTL NN evidence folder), the same hop intervals from the RTL bench
    are shown beside them.
    """
    receipt = json.loads(verified_bytes(receipt_path, receipt_digest, limit=1 << 20))
    if receipt["exit"] != 0 or receipt["evidence_level"] != "BOARD_MEASURED":
        raise ValueError("not a passing BOARD_MEASURED receipt")
    entry, manifest = locked_target(receipt["target"])
    if receipt["contract_sha256"] != entry["contract_sha256"]:
        raise ValueError("the receipt was made with another contract of this target")
    board = manifest["board"]
    registers, clock = board["expected_registers"], board["fclk0_mhz"]
    expected = {"id": int(registers["ID"], 16), "candidate": registers["CAND_ID"], "params": int(registers["PARAMS"], 16),
                "clock_mhz": clock, "bitstream_sha256": {"fv2.bit": board["bitstream"]["sha256"],
                                                         "fv2.hwh": board["hwh"]["sha256"]}}
    cases = {}
    for case, audit in receipt["cases"].items():
        name = f"{case}.jsonl"
        raw = verified_bytes(receipt_path.parent / name, receipt["files_sha256"][name], limit=1 << 22)
        events = [json.loads(line) for line in raw.splitlines()]
        identity = next(e for e in events if e["event"] == "identity")
        if {key: identity.get(key) for key in expected} != expected:
            raise ValueError(f"{case}: registers, clock or bitstream differ from the locked {receipt['target']}")
        boots = [e for e in events if e["event"] == "boot"]
        record = 1 if "hops" not in audit["boots"][0] else len(boots[0]["entries"]) // audit["boots"][0]["hops"]
        rows = []
        for boot in boots:
            words = [w for _, w in boot["entries"]]
            if crc32(pack(f"<{len(words)}I", *words)) != boot["crc"] or boot["count"] != len(words):
                raise ValueError(f"{case}: board CRC or count differs from the captured words")
            ticks = [t for t, _ in boot["entries"]]
            rows.append({"boot": boot["boot"], "words": len(words), "first_tick": ticks[0], "last_tick": ticks[-1],
                         "tick_span": ticks[-1] - ticks[0], "host_seconds": boot["seconds"],
                         **(hop_intervals(boot["entries"], record) if record > 1 else {})})
        item = {"verdict": audit["verdict"], "boots": rows,
                "boots_identical_words": len({tuple(w for _, w in b["entries"]) for b in boots}) == 1}
        rtl = rtl_root and rtl_root / case / "verilator-run.stdout"
        if record > 1 and rtl and rtl.is_file():
            entries = []
            for line in rtl.read_text(encoding="ascii").splitlines():
                part = line.split()
                if part[:2] == ["V2_OUT", "0"]:
                    entries.append((int(part[3]), int(part[4], 16)))
            item["rtl_boot0"] = hop_intervals(entries, record)
        cases[case] = item
    return {"run_id": receipt["run_id"], "evidence_level": "BOARD_MEASURED", "target": receipt["target"],
            "clock_mhz": clock, "cases": cases, "physical_single_step": False, "cpi": None,
            "mac_active_utilization": None,
            "scope": ("OUT_TS cycle stamps of the head word of each output record; board intervals include waiting "
                      "for the Python host to feed input, RTL intervals come from the bench feeding at full rate")}
