"""The offline board profiles on archived board runs, and on copies with one thing changed and every hash redone."""
from binascii import crc32
from hashlib import sha256
import json
from pathlib import Path
from struct import pack
import tempfile
import unittest

from fv import ROOT, staged_v2_target
from run_sdk_smoke import module_at

profile = module_at("tested_board_profile", ROOT / "packages/fault-debug/board_profile.py")
K4 = ROOT / "evidence/k8-k4-physical-a-20261207T061638Z-3625f0ff"
V2 = {"fv2-pynq-k4_75": (ROOT / "evidence/k7-v2-board-20261210T115444Z-447ef5c5",
                         ROOT / "evidence/k7-v2-nn-20261210T102409Z-03684fef"),
      "fv2-pynq-h2t-k4_62": (ROOT / "evidence/k8-v2-h2t-board-20261220T084949Z-7871b5d0",
                             ROOT / "evidence/k7-v2-nn-20261219T140440Z-b849c0bb")}


def locked(target):
    return staged_v2_target(target, False)


def digest(raw):
    return sha256(raw).hexdigest()


def lines(raw):
    return [json.loads(line) for line in raw.splitlines()]


class Copy(tempfile.TemporaryDirectory):
    """A board run whose records and receipt are changed by a function and whose hashes all agree again."""

    def __init__(self, source, change, cases=("physical",)):
        super().__init__()
        receipt = json.loads((source / "receipt.json").read_bytes())
        logs = {case: lines((source / f"{case}.jsonl").read_bytes()) for case in cases}
        change(receipt, logs)
        self.receipt = Path(self.name) / "receipt.json"
        for case, events in logs.items():
            raw = "".join(json.dumps(event) + "\n" for event in events).encode()
            (self.receipt.parent / f"{case}.jsonl").write_bytes(raw)
            receipt["files_sha256"][f"{case}.jsonl"] = digest(raw)
        self.receipt.write_bytes(json.dumps(receipt).encode())
        self.digest = digest(self.receipt.read_bytes())


class K4Tests(unittest.TestCase):
    def test_archived_run(self):
        raw = (K4 / "receipt.json").read_bytes()
        result = profile.summarize_k4(K4 / "receipt.json", digest(raw))
        self.assertEqual(result["profile"], [{"boot": boot, "first_fifo_tick": 688, "last_fifo_tick": 726,
                                              "fifo_tick_span": 38, "fifo_words": 4} for boot in (0, 1)])
        self.assertEqual((result["cpi"], result["mac_active_utilization"], result["physical_single_step"]),
                         (None, None, False))
        with self.assertRaisesRegex(ValueError, "size or digest mismatch"):
            profile.summarize_k4(K4 / "receipt.json", digest(raw + b" "))

    def test_size_limits(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "x"
            for size, good in ((0, False), (1, True), (8, True), (9, False)):
                path.write_bytes(raw := b"x" * size)
                if good:
                    self.assertEqual(profile.verified_bytes(path, digest(raw), limit=8), raw)
                else:
                    with self.assertRaisesRegex(ValueError, "size or digest"):
                        profile.verified_bytes(path, digest(raw), limit=8)

    def refused(self, message, change):
        copy = Copy(K4, change)
        with self.subTest(message), copy, self.assertRaisesRegex(ValueError, message):
            profile.summarize_k4(copy.receipt, copy.digest)

    def test_receipt_and_records_must_agree(self):
        def both(receipt, logs, name, change):
            """Change the boot or FIFO records in the receipt and in the log alike."""
            for rows in (receipt["boots" if name == "boot" else "fifo"],
                         [event for event in logs["physical"] if event["event"] == name]):
                change(rows)

        def entries(rows, change):
            for row in rows:
                change(row["entries"])
                row["crc"] = crc32(pack(f"<{len(row['entries'])}I", *(word & 0xFFFFFFFF for _, word in row["entries"])))

        mismatch = "does not match the captured FIFO and boot records"
        for change in (lambda r, p: r.update(exit=1), lambda r, p: r.update(exit=False),
                       lambda r, p: r.update(evidence_level="SIMULATED"),
                       lambda r, p: p["physical"].append(p["physical"][-1]),
                       lambda r, p: r["board"].update(id=1), lambda r, p: p["physical"][-1].update(ok=1),
                       lambda r, p: r["fifo"][1].update(crc=0), lambda r, p: r["boots"][1].update(pstat=0)):
            self.refused(mismatch, change)
        for name, value in (("id", 0xF2B00200), ("candidate", 3), ("clock_mhz", 76.87), ("clock_mhz", 76.98)):
            def board(r, p, name=name, value=value):
                for row in (r["board"], p["physical"][1]):
                    row[name] = value
            self.refused("unsupported K4 board identity", board)
        for name, value in (("boot", 7), ("status", 0x00090009), ("pstat", 0)):
            self.refused("unexpected K4 boot index or terminal status",
                         lambda r, p, name=name, value=value: both(r, p, "boot", lambda rows: rows[1].update({name: value})))
        self.refused("unexpected K4 boot index", lambda r, p: both(r, p, "fifo", lambda rows: rows[1].update(boot=0)))
        for change in (lambda rows: rows[1].update(entries=[]), lambda rows: rows[1]["entries"][0].append(0)):
            self.refused("tick and word pairs", lambda r, p, change=change: both(r, p, "fifo", change))
        for change in (lambda pairs: pairs[1].__setitem__(0, pairs[0][0]), lambda pairs: pairs[0].__setitem__(0, -1),
                       lambda pairs: pairs[0].__setitem__(0, 1.5), lambda pairs: pairs[-1].__setitem__(0, 1 << 32),
                       lambda pairs: pairs[2].__setitem__(1, (1 << 32) + 14)):
            self.refused("ticks, words or CRC are invalid",
                         lambda r, p, change=change: both(r, p, "fifo", lambda rows: entries(rows, change)))
        self.refused("ticks, words or CRC are invalid",
                     lambda r, p: both(r, p, "fifo", lambda rows: rows[0].update(crc=rows[0]["crc"] ^ 1)))


class V2Tests(unittest.TestCase):
    def test_both_boards_keep_the_interval_of_the_rtl(self):
        """pu3_gap needs more cycles per hop than the host needs to feed it, so the board runs at the RTL interval."""
        for target, (board, rtl) in V2.items():
            with self.subTest(target):
                raw = (board / "receipt.json").read_bytes()
                result = profile.summarize_v2(board / "receipt.json", digest(raw), locked, rtl)
                case = result["cases"]["pu3_gap"]
                expected = {"hops": 40, "cycles_per_hop": {"min": 71935, "median": 72367, "max": 72583}}
                self.assertEqual(case["rtl_boot0"], expected)
                for index, boot in enumerate(case["boots"]):
                    self.assertEqual((boot["boot"], boot["words"], {key: boot[key] for key in expected}),
                                     (index, 200, expected))
                self.assertTrue(all(item["boots_identical_words"] for item in result["cases"].values()))
                self.assertEqual((result["target"], result["clock_mhz"], len(result["cases"])),
                                 (target, *((76.923077, 16) if target == "fv2-pynq-k4_75" else (62.5, 20))))
                self.assertNotIn("hops", result["cases"]["sdk"]["boots"][0])
                with tempfile.TemporaryDirectory() as folder:                       # no log of the models, one of a program
                    (Path(folder) / "sdk").mkdir()
                    (Path(folder) / "sdk/verilator-run.stdout").write_bytes(b"V2_OUT 0 0 5 1\nV2_OUT 0 1 9 2\n")
                    for rtl_root in (None, Path(folder)):
                        without = profile.summarize_v2(board / "receipt.json", digest(raw), locked, rtl_root)
                        self.assertFalse(any("rtl_boot0" in item for item in without["cases"].values()))

    def test_hop_intervals(self):
        self.assertEqual(profile.hop_intervals([(5, 0), (6, 0)], 2), {"hops": 1, "cycles_per_hop": None})
        self.assertEqual(profile.hop_intervals([(tick, 0) for tick in (0, 1, 30, 31, 40, 41, 60, 61)], 2),
                         {"hops": 4, "cycles_per_hop": {"min": 10, "median": 20, "max": 30}})

    def test_refusals(self):
        def reduced(change):
            def apply(receipt, logs):
                receipt["cases"] = {case: receipt["cases"][case] for case in logs}
                change(receipt, logs)
            return apply

        def words(receipt, logs):
            boot = next(event for event in logs["sdk"] if event["event"] == "boot" and event["boot"] == 1)
            boot["entries"][0][1] ^= 1
            boot["crc"] = crc32(pack(f"<{len(boot['entries'])}I", *(word for _, word in boot["entries"])))

        def field(event, key, value):
            return lambda receipt, logs: next(row for row in logs["sdk"] if row["event"] == event).update({key: value})

        other = V2["fv2-pynq-h2t-k4_62"][0]
        board, _ = V2["fv2-pynq-k4_75"]
        copy = Copy(board, reduced(words), ("sdk",))
        with copy:
            result = profile.summarize_v2(copy.receipt, copy.digest, locked)
            self.assertFalse(result["cases"]["sdk"]["boots_identical_words"])
            (copy.receipt.parent / "sdk.jsonl").write_bytes(b"{}\n")
            with self.assertRaisesRegex(ValueError, "size or digest"):
                profile.summarize_v2(copy.receipt, copy.digest, locked)
        identity = next(event for event in lines((board / "sdk.jsonl").read_bytes()) if event["event"] == "identity")
        foreign = next(event for event in lines((other / "sdk.jsonl").read_bytes()) if event["event"] == "identity")
        self.assertNotEqual(identity["bitstream_sha256"], foreign["bitstream_sha256"])
        for message, change in (
                ("not a passing BOARD_MEASURED", lambda r, p: r.update(exit=1)),
                ("not a passing BOARD_MEASURED", lambda r, p: r.update(evidence_level="RTL_SIMULATED")),
                ("UNSUPPORTED_TARGET", lambda r, p: r.update(target="fv2-asic-h2c")),
                ("another contract", lambda r, p: r.update(target="fv2-pynq-h2t-k4_62")),
                ("another contract", lambda r, p: r.update(contract_sha256="0" * 64)),
                ("differ from the locked", field("identity", "id", 0xF2B00200)),
                ("differ from the locked", field("identity", "candidate", 3)),
                ("differ from the locked", field("identity", "params", 0x90083129)),
                ("differ from the locked", field("identity", "clock_mhz", foreign["clock_mhz"])),
                ("differ from the locked", field("identity", "bitstream_sha256", foreign["bitstream_sha256"])),
                ("CRC or count differs", field("boot", "crc", 0)),
                ("CRC or count differs", field("boot", "count", 1))):
            copy = Copy(board, reduced(change), ("sdk",))
            with self.subTest(message), copy, self.assertRaisesRegex(ValueError, message):
                profile.summarize_v2(copy.receipt, copy.digest, locked)


if __name__ == "__main__":
    unittest.main()
