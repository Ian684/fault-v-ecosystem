"""Offline rehearsal of tests/audit_g10b_board.py on a real B10 bundle with synthetic receipts.

The receipts are written here from the ecosystem oracle with made-up timestamps; they exercise the parser and the
rejection paths only and are never evidence. Needs the local PTB-XL copy and the built bundles; skipped otherwise.
Run with python -I.
"""
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from zlib import crc32

try:
    import numpy  # noqa: F401
except ModuleNotFoundError:
    raise unittest.SkipTest("numpy is not installed in this interpreter") from None

sys.path.insert(0, str(Path(__file__).resolve().parent))
import audit_g10b_board as audit  # noqa: E402

BUNDLES = Path("E:/Codex/board-archive-20261221-g10b/bundles-run2")
BUILD = Path("E:/Codex/Fault_V2_Diamond/fault-v/v2/fpga/g8_board/out/K4_50/build.json")


def synthetic(job, reference, build, hashes):
    lines = [dict(t="begin", evidence_class="BOARD_MEASURED", time="x", host="pynq", job=job, sha256=hashes,
                  job_sha256=hashes["job.json"], overlay_s=1.0, fclk0_mhz=50.0,
                  regs=dict(id=audit.PL_ID, cand=build["cand"], params=build["params"])),
             dict(t="mmio_check", ok=True, in_pushed=1, in_level=1)]
    for si, (unit, _, count, nh) in enumerate(job["segments"]):
        clock, busy, jobs, crc = 100, 0, 0, 0
        for h in range(nh):
            ts = [clock + 10 * i for i in range(audit.FW)]
            busy, jobs = busy + 5, jobs + 1
            words = [0xF3000000 | h, *reference[unit][h], 0xF4000000 | h, busy, jobs]
            crc = crc32(b"".join(w.to_bytes(4, "little") for w in words), crc)
            lines.append(dict(t="hop", seg=si, unit=unit, hop_index=h, ts=ts, words=words, max_out_level=1,
                              in_level_zero=False))
            clock = ts[-1] + 10
        lines.append(dict(t="seg_end", seg=si, unit=unit, hops=nh, boot_ok=True, boot_s=0.1, sent_words=count,
                          drained_words=nh * audit.FW, partial=[], terminal=None, host_crc=f"{crc:08x}",
                          hw_crc=f"{crc:08x}", hw_count=nh * audit.FW, hw_consumed=count, hw_pushed=count,
                          hw_cycles=clock + 1000, hw_seq_busy=busy, status="00000100", program_status="0",
                          wall_s=1.0, error=None))
    lines.append(dict(t="end", ok=True, wall_s=1.0))
    return lines


@unittest.skipUnless(sys.flags.isolated and (BUNDLES / "B10/job.json").exists() and BUILD.exists(),
                     "needs python -I, the built bundles and the K4_50 build.json")
class Rehearsal(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.model, cls.samples, cls.fold = audit.load_inputs(None)
        job = json.loads((BUNDLES / "B10/job.json").read_text())
        units = [u for u, *_ in job["segments"]]
        cls.reference = audit.references(cls.model, cls.samples, units)
        cls.build = audit.build_registers(json.loads(BUILD.read_text()))
        cls.tmp = Path(tempfile.mkdtemp())
        shutil.copytree(BUNDLES / "B10", cls.tmp / "B10")
        cls.job = job
        cls.hashes = {n: audit.digest((cls.tmp / "B10" / n).read_bytes()) for n in audit.FILES}

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp)

    def run_with(self, mutate=None):
        lines = synthetic(self.job, self.reference, self.build, self.hashes)
        if mutate:
            mutate(lines)
        (self.tmp / "B10/receipts.jsonl").write_text("".join(json.dumps(x) + "\n" for x in lines))
        return audit.audit_bundle(self.tmp / "B10", self.model, self.samples, self.reference, self.build)

    def test_clean_synthetic_receipt_passes(self):
        _, units, hops, _ = self.run_with()
        self.assertEqual((len(units), hops), (30, 30 * 156))

    def assert_rejected(self, mutate):
        with self.assertRaises(audit.AuditError):
            self.run_with(mutate)

    def test_flipped_logit(self):
        def mutate(lines):
            lines[50]["words"][2] ^= 1
        self.assert_rejected(mutate)

    def test_wrong_class(self):
        def mutate(lines):
            lines[50]["words"][audit.K + 2] = (lines[50]["words"][audit.K + 2] + 1) % audit.K
        self.assert_rejected(mutate)

    def test_wrong_crc(self):
        def mutate(lines):
            end = next(x for x in lines if x["t"] == "seg_end")
            end["hw_crc"] = "00000000"
        self.assert_rejected(mutate)

    def test_dropped_hop(self):
        self.assert_rejected(lambda lines: lines.pop(10))

    def test_wrong_board_params(self):
        def mutate(lines):
            lines[0]["regs"]["params"] ^= 1
        self.assert_rejected(mutate)

    def test_wrong_clock(self):
        def mutate(lines):
            lines[0]["fclk0_mhz"] = 75.0
        self.assert_rejected(mutate)

    def test_failed_end(self):
        def mutate(lines):
            lines[-1]["ok"] = False
        self.assert_rejected(mutate)


if __name__ == "__main__":
    unittest.main()
