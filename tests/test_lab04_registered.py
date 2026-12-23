"""LAB04: the registration needs the owner's approval, the statistics follow it, and the audit keeps every failure."""
import copy
import hashlib
import json
from pathlib import Path
import statistics
import sys
import tempfile
import unittest
from unittest import mock

try:
    import numpy as np
except ModuleNotFoundError:
    raise unittest.SkipTest("numpy is not installed in this interpreter") from None

sys.path.insert(0, str(Path(__file__).resolve().parent))
import lab04_registered as lab  # noqa: E402
import run_lab04_registered as runner  # noqa: E402

HARDWARE = runner.pilot.TUNE.is_dir() and runner.pilot.probe.HW.is_dir()

UNITS = [str(u) for u in range(100, 130)]
HOPS = 13


def cell(factor, n=30, warm=HOPS - 3, jitter=0.0):
    rng = np.random.default_rng(7)
    out = {}
    for i, u in enumerate(UNITS[:n]):
        scale = 1000 * (1 + 0.01 * i) * factor * (1 + jitter * rng.standard_normal())
        out[u] = {"status": "OK", "exact": True, "values": [99999] * 3 + [scale] * warm}
    return out


class Registration(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        raw = (lab.ROOT / "contracts/lab04_registration.json").read_bytes()
        self.digest = hashlib.sha256(raw).hexdigest()
        for path in ["contracts/lab04_registration.json", *json.loads(raw)["locked_files"]]:
            (self.root / path).parent.mkdir(parents=True, exist_ok=True)
            (self.root / path).write_bytes((lab.ROOT / path).read_bytes())

    def approve(self, digest, name="owner-approval-20261223-lab04-registration", code=0):
        folder = self.root / "evidence" / name
        folder.mkdir(parents=True)
        (folder / "receipt.json").write_text(json.dumps(dict(run_id=name, exit=code, approves_registration_sha256=digest)))

    def refused(self, message="not approved"):
        with self.assertRaisesRegex(ValueError, message):
            lab.registration(root=self.root)

    def test_needs_the_approval_of_exactly_this_contract(self):
        self.refused()
        self.assertEqual(lab.registration(approved=False, root=self.root)[1:], (self.digest, None))      # the rehearsal
        self.approve("0" * 64)
        self.refused()
        self.approve(self.digest, "owner-approval-20261224-lab04-registration", code=1)
        self.refused()
        self.approve(self.digest, "owner-approval-20261225-lab04-registration")
        self.assertEqual(lab.registration(root=self.root)[1:], (self.digest, "owner-approval-20261225-lab04-registration"))
        contract = self.root / "contracts/lab04_registration.json"
        contract.write_bytes(contract.read_bytes().replace(b'"min_units": 30', b'"min_units": 3'))
        self.refused()

    def test_changed_script_is_refused(self):
        self.approve(self.digest)
        for path in json.loads((self.root / "contracts/lab04_registration.json").read_bytes())["locked_files"]:
            with self.subTest(path):
                data = (self.root / path).read_bytes()
                (self.root / path).write_bytes(data + b" ")
                self.refused("changed after the registration")
                (self.root / path).write_bytes(data)
        lab.registration(root=self.root)

    def test_no_run_without_approval(self):
        with mock.patch.object(lab, "ROOT", self.root), mock.patch.object(lab.registration, "__defaults__", (True, self.root)), \
                mock.patch.object(runner, "run") as run, mock.patch.object(runner, "test_streams") as streams:
            for arguments in (["--run"], ["--verify", "evidence/x"]):
                with mock.patch.object(sys, "argv", ["run", *arguments]), self.assertRaisesRegex(ValueError, "not approved"):
                    runner.main()
            run.assert_not_called()
            streams.assert_not_called()


@unittest.skipUnless(HARDWARE, "needs the hardware repository and its PTB-XL tune streams")
class Contract(unittest.TestCase):
    def test_matches_its_sources(self):
        reg, _, _ = lab.registration(approved=False)
        pilot = json.loads((lab.ROOT / "evidence" / reg["pilot"] / "audit.json").read_bytes())
        self.assertEqual(reg["cells"], [[c["model"], c["hop"], c["hops"]] for c in pilot["cells"] if c["warm_hops"] >= 40])
        manifest = json.loads(runner.blob(reg["units_manifest"]["path"], runner.pilot.ECG_COMMIT))
        self.assertEqual((len(set(reg["units"])), reg["units"]), (30, manifest["units"]))
        frozen = json.loads(runner.blob("benchmarks/g10b/registry.json", runner.pilot.ECG_COMMIT))
        self.assertEqual({k: reg["statistics"][k] for k in ("warmup", "draws", "seed")},
                         {k: frozen["statistics"][k] for k in ("warmup", "draws", "seed")})
        self.assertEqual((reg["primary"][1:], reg["statistics"]["min_effect"], len(reg["units"])),
                         ([frozen["primary"]["model"], frozen["primary"]["hop"]], frozen["statistics"]["min_diff"], frozen["units"]))
        records = runner.b10_records(reg)
        self.assertEqual(len(records), 30 * 8)
        self.assertTrue(all(len(records[m, hop, u]["l2"]) >= hops for m, hop, hops in reg["cells"] for u in reg["units"]))


def trace(core, want, cost):
    """The log of a simulation that is exact and needs cost(hop) cycles for each hop."""
    lines, cycle = [], 100
    for hop, r in enumerate(want):
        words = [0xf3000000 | hop, 0xf2000000 | hop, *r["logits"], r["cls"], 0xf4000000 | hop]
        at = [cycle, *range(cycle + 1, cycle + len(words) - 2), cycle + cost(hop), cycle + cost(hop) + 5]
        lines += [f"PORT {c} {10 * c + 7} {word & 0xffffffff:08x}" for c, word in zip(at, words)]
        cycle = at[-1] + 40
    halt = {"B3": "HALT cause=9", "B4": "HALT trap=1", "B5": "HALT done=1"}[core]
    return "\n".join([*lines, f"PORT {cycle} {10 * cycle + 7} 00000001", f"{halt} status=1 cycles={cycle} bad_access=0",
                      "STACK 10003000 10003800", "DONE"]) + "\n"


@unittest.skipUnless(HARDWARE, "needs the hardware repository and its PTB-XL tune streams")
class Audit(unittest.TestCase):
    """The audit on made-up traces of 30 pieces of the tune fold, in one small cell."""
    @classmethod
    def setUpClass(cls):
        reg, _, _ = lab.registration(approved=False)
        cls.reg = reg | {"cells": [["ecg5_flat", 32, 6]], "units": [f"u{i}" for i in range(30)]}
        whole = runner.pilot.stream("tune", "ecg5_flat", None)
        cls.streams = {(u, "ecg5_flat"): whole[1000 * i:1000 * i + 192] for i, u in enumerate(cls.reg["units"])}
        cls.rows, cls.b10 = {}, {}
        for i, u in enumerate(cls.reg["units"]):
            want = runner.pilot.expected("ecg5_flat", cls.streams[u, "ecg5_flat"], 32)
            for core, factor in (("B3", 5), ("B4", 1), ("B5", 0.5)):
                cost = lambda hop: 9999 if hop < 3 else int((1000 + 10 * i) * factor)       # noqa: E731
                cls.rows[f"{core}_ecg5_flat_32_{u}"] = dict(status="OK", log=trace(core, want, cost))
            cls.b10["ecg5_flat", 32, u] = dict(status="OK", exact=True, cls=[w["cls"] for w in want] + [0], l2=[7, 7, 7] + [1000 + 10 * i] * 3 + [1])

    def result(self, change=None):
        rows, b10 = copy.deepcopy(self.rows), copy.deepcopy(self.b10)
        if change:
            change(rows, b10)
        return runner.audit(self.reg, rows, self.streams, b10)

    def test_known_ratios_and_verdicts(self):
        result = self.result()
        self.assertEqual([(r["base"], r["median"], r["verdict"], r["primary"]) for r in result["comparisons"]],
                         [("B3", 5, "CANDIDATE_FASTER", False), ("B4", 1, "NO_CLAIM", False), ("B5", 0.5, "BASELINE_FASTER", True)])
        self.assertEqual((result["complete"], result["exact_hops"]), (True, 3 * 30 * 6))
        self.assertEqual(result["comparisons"][0]["cycles"]["u2"], [5100, 1020])

    def test_failed_simulations_stay_in_the_denominator(self):
        def edit(old, new):
            def change(rows, _):
                log = rows["B3_ecg5_flat_32_u4"]["log"]
                self.assertIn(old, log)
                rows["B3_ecg5_flat_32_u4"]["log"] = log.replace(old, new, 1)
            return change
        first = self.rows["B3_ecg5_flat_32_u4"]["log"].splitlines()
        cases = {"time limit": lambda rows, _: rows.update({"B3_ecg5_flat_32_u4": dict(status="TIMEOUT", reason="900 s", log="")}),
                 "wrong logit": edit(first[2], first[2][:-1] + ("0" if first[2][-1] != "0" else "1")),
                 "missing hop": edit("\n".join(first[:9]) + "\n", ""), "other halt": edit("cause=9", "cause=2"),
                 "stopped by the testbench": edit("DONE", "TIMEOUT"), "stack in the data": edit("10003800", "10003000")}
        for name, change in cases.items():
            with self.subTest(name):
                result = self.result(change)
                b3, b4, _ = result["comparisons"]
                self.assertEqual((b3["n_units"], b3["n_ok"], b3["failed_or_missing"], list(b3["reasons"]), b3["verdict"], result["complete"]),
                                 (30, 29, ["u4"], ["u4"], "INCOMPLETE", False))
                self.assertEqual(b4["verdict"], "NO_CLAIM")

    def test_the_two_references_must_agree(self):
        def change(_, b10):
            b10["ecg5_flat", 32, "u7"]["cls"][5] ^= 1
        with self.assertRaisesRegex(ValueError, "u7: the two references disagree"):
            self.result(change)

    def test_gate_needs_every_trace_of_the_pilot(self):
        reg, _, _ = lab.registration(approved=False)
        with runner.tarfile.open(lab.ROOT / "evidence" / reg["pilot"] / "traces.tar.gz") as tar:
            rows = {m.name.removesuffix(".log"): dict(log=tar.extractfile(m).read().decode()) for m in tar if "_tune" in m.name}
        rows = {k: r for k, r in rows.items() if k.endswith(("_32_tune", "_64_tune"))}
        runner.gate(reg, rows)
        with self.assertRaisesRegex(ValueError, "incomplete"):
            runner.gate(reg, dict(list(rows.items())[1:]))
        rows["B5_ecg5_gap_64_tune"] = dict(log=rows["B5_ecg5_gap_64_tune"]["log"].replace("PORT", "PORT ", 1))
        with self.assertRaisesRegex(ValueError, "differs from the pilot"):
            runner.gate(reg, rows)

    def test_finished_simulation_is_not_repeated(self):
        item = dict(model="ecg5_flat", hop=32, hops=6)
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(runner.pilot, "simulate") as simulate:
            done = Path(folder)
            simulate.side_effect = runner.subprocess.TimeoutExpired("sim", 900)
            key, row = runner.simulate(None, done, "B3", item, "u1")
            self.assertEqual((key, row["status"], row["log"]), ("B3_ecg5_flat_32_u1", "TIMEOUT", ""))
            simulate.side_effect = ValueError("$fatal")
            self.assertEqual(runner.simulate(None, done, "B3", item, "u2")[1]["status"], "ERROR")
            simulate.side_effect = None
            simulate.return_value = ("", dict(image_sha256="x", seconds=1), "log")
            self.assertEqual(runner.simulate(None, done, "B3", item, "u1")[1]["status"], "TIMEOUT")       # kept as it was
            self.assertEqual(runner.simulate(None, done, "B3", item, "u3")[1], dict(status="OK", image_sha256="x", seconds=1, log="log"))
            self.assertEqual(simulate.call_count, 3)


class Compare(unittest.TestCase):
    def test_warmup_is_dropped(self):
        self.assertEqual(lab.unit_median([9, 9, 9, 1, 2, 3], 3), 2)
        with self.assertRaises(ValueError):
            lab.unit_median([1, 2, 3], 3)

    def test_clear_candidate_win(self):
        r = lab.compare(cell(3.0), cell(1.0), UNITS, HOPS)
        self.assertEqual((r["n_units"], r["n_ok"], r["failed_or_missing"]), (30, 30, []))
        self.assertAlmostEqual(r["median"], 3.0)
        self.assertEqual(r["verdict"], "CANDIDATE_FASTER")

    def test_baseline_win_and_no_claim(self):
        self.assertEqual(lab.compare(cell(0.5), cell(1.0), UNITS, HOPS)["verdict"], "BASELINE_FASTER")
        self.assertEqual(lab.compare(cell(1.03), cell(1.0), UNITS, HOPS)["verdict"], "NO_CLAIM")  # under 5%

    def test_ci_straddling_one_is_no_claim(self):
        base = cell(1.0)
        for i, u in enumerate(UNITS):
            base[u]["values"][3:] = [1000 * (1 + 0.01 * i) * (1.6 if i % 2 else 0.7)] * 10
        r = lab.compare(base, cell(1.0), UNITS, HOPS)
        self.assertLess(r["ci95"][0], 1)
        self.assertEqual(r["verdict"], "NO_CLAIM")

    def test_fewer_than_30_units_is_limited(self):
        r = lab.compare(cell(3.0, n=29), cell(1.0, n=29), UNITS[:29], HOPS)
        self.assertEqual(r["verdict"], "LIMITED")

    def test_failures_stay_in_the_denominator(self):
        for mutate in ("status", "exact", "missing"):
            with self.subTest(mutate=mutate):
                base = cell(3.0)
                if mutate == "status":
                    base[UNITS[4]]["status"] = "TIMEOUT"
                elif mutate == "exact":
                    base[UNITS[4]]["exact"] = False
                else:
                    del base[UNITS[4]]
                r = lab.compare(base, cell(1.0), UNITS, HOPS)
                self.assertEqual((r["n_units"], r["n_ok"], r["failed_or_missing"]), (30, 29, [UNITS[4]]))
                self.assertEqual(r["verdict"], "INCOMPLETE")

    def test_both_sides_use_the_registered_hops_only(self):
        cand = cell(1.0)
        for record in cand.values():
            record["values"] += [1] * 50                    # the candidate ran the whole record; its later hops differ
        self.assertAlmostEqual(lab.compare(cell(3.0), cand, UNITS, HOPS)["median"], 3.0)
        base = cell(3.0)
        base[UNITS[7]]["values"].pop()
        r = lab.compare(base, cand, UNITS, HOPS)
        self.assertEqual((r["failed_or_missing"], r["verdict"]), ([UNITS[7]], "INCOMPLETE"))

    def test_unregistered_or_duplicate_units_are_refused(self):
        base = cell(3.0)
        base["999"] = base[UNITS[0]]
        with self.assertRaisesRegex(ValueError, "unregistered"):
            lab.compare(base, cell(1.0), UNITS, HOPS)
        with self.assertRaisesRegex(ValueError, "duplicate"):
            lab.compare(cell(3.0), cell(1.0), UNITS + UNITS[:1], HOPS)

    def test_bootstrap_depends_on_registered_order(self):
        # Same multiset of ratios, different order: the median is equal, the draws are not.
        base, cand = cell(1.0, jitter=0.3), cell(1.0)
        a = lab.compare(base, cand, UNITS, HOPS)
        b = lab.compare(base, cand, list(reversed(UNITS)), HOPS)
        self.assertEqual(a["median"], b["median"])
        self.assertNotEqual(a["ci95"], b["ci95"])

    def test_cell_median_is_the_median_of_unit_ratios(self):
        # The bootstrap itself is checked against archived receipts in tests/test_paired_stats.py.
        ratios = [1 + 0.013 * i for i in range(30)]
        self.assertEqual(statistics.median(ratios), lab.compare(
            {u: {"status": "OK", "exact": True, "values": [0, 0, 0, r]} for u, r in zip(UNITS, ratios)},
            {u: {"status": "OK", "exact": True, "values": [0, 0, 0, 1]} for u in UNITS}, UNITS, 4)["median"])


if __name__ == "__main__":
    unittest.main()
