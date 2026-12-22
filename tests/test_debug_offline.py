"""FaultDebug's readers of finished runs: the RTL profiler, the trace comparison and the waveform reader."""
from hashlib import sha256
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

from fv import ROOT, read_json
from run_debug_vcd import BAD, GOOD, fixture
from run_sdk_smoke import module_at

profiler = module_at("tested_profiler", ROOT / "packages/fault-debug/profiler.py")
trace = module_at("tested_trace", ROOT / "packages/fault-debug/trace.py")
try:
    import vcd  # noqa: F401
except ImportError:                                 # the debug environment of this checkout has the (pure Python) reader
    sys.path.append(str(ROOT / ".tooling/fault-debug-env/Lib/site-packages"))
try:
    waveform = module_at("tested_waveform", ROOT / "packages/fault-debug/waveform.py")
except ImportError:
    waveform = None


def events(boot, **cycles):
    return [f"FV_PROFILE_EVENT {boot} {cycle} {name.upper()}" for name, row in cycles.items() for cycle in row]


# Two boots with GPIO marks at cycles 10 and 20. The snapshots of the second boot go on counting from the first boot.
LOG = ["a line of another program", "FV_DMA_READ 0 a 1", "FV_DMA_WRITE 0 b 1", "FV_DMA_WRITE 0 c 1", "FV_ACC_READ 1 d 1",
       *events(0, retire=(2, 5, 8, 12, 15, 25), dot4_issue=(11,), dot4_busy=(12, 13, 14)),
       "FV_TIMING 0 1 10", "FV_PROFILE 0 1 10 3 0 0", "FV_TIMING 0 2 20", "FV_PROFILE 0 2 20 5 1 3",
       "FV_FINAL 0 00000005 00000000 00000000 1 6",
       *events(1, retire=(1, 9, 11, 19, 20, 30), dot4_issue=(4, 12), dot4_busy=(5, 6, 7, 13, 14, 15)),
       "FV_TIMING 1 1 10", "FV_PROFILE 1 1 10 8 2 6", "FV_TIMING 1 2 20", "FV_PROFILE 1 2 20 11 3 9",
       "FV_FINAL 1 00000005 00000000 00000000 1 6", "FV_SOC_DONE"]
RUN = {"run_id": "r", "exit": 0, "hardware_commit": "c", "kernel_cycles": [10], "rtl_observations": [
    {"retirements": 6, "dma": [["read", 10, 1], ["write", 11, 1], ["write", 12, 1]], "accelerator": []},
    {"retirements": 6, "dma": [], "accelerator": [["read", 13, 1]]}]}


def profiled(log, run=RUN, end="\n", digest=None):
    with tempfile.TemporaryDirectory() as name:
        folder = Path(name)
        (folder / "rtl").mkdir()
        raw = ("\n".join(log) + end).encode("ascii")
        (folder / "rtl/xsim.stdout").write_bytes(raw)
        receipt = {**run, "files_sha256": {"rtl/xsim.stdout": digest or sha256(raw).hexdigest()}}
        (folder / "receipt.json").write_text(json.dumps(receipt))
        return profiler.summarize(folder / "receipt.json")


class ProfilerTests(unittest.TestCase):
    def test_counts_by_hand(self):
        result = profiled(LOG)
        measured = [{key: boot[key] for key in ("marker_interval_cycles", "marker_interval_retired", "cpi",
                                                "marker_interval_dot4_issues", "dot4_issue_cycle_fraction",
                                                "marker_interval_dot4_occupied_cycles", "retired_full_firmware",
                                                "dot4_pipeline_occupied_cycle_fraction")} for boot in result["boots"]]
        self.assertEqual([tuple(row.values()) for row in measured],
                         [(10, 2, 5.0, 1, 0.1, 3, 6, 0.3), (10, 3, 10 / 3, 1, 0.1, 3, 6, 0.3)])
        self.assertEqual([boot["word_transactions_full_firmware"] for boot in result["boots"]],
                         [{"dma_reads": 1, "dma_writes": 2, "dot4_reads": 0, "dot4_writes": 0},
                          {"dma_reads": 0, "dma_writes": 0, "dot4_reads": 1, "dot4_writes": 0}])
        self.assertEqual(result["boots"][0]["transaction_bytes_full_firmware"]["dma_writes"], 8)
        self.assertEqual([boot["mac_active_utilization"] for boot in result["boots"]], [None, None])

    def test_older_logs_have_fewer_columns(self):
        four = [" ".join(line.split()[:6]) if line.startswith("FV_PROFILE ") else line for line in LOG]
        four = [line for line in four if not line.endswith("DOT4_BUSY")]
        boots = profiled(four)["boots"]
        self.assertEqual([(boot["cpi"], "marker_interval_dot4_occupied_cycles" in boot) for boot in boots],
                         [(5.0, False), (10 / 3, False)])
        bare = [line for line in LOG if not line.startswith("FV_PROFILE")]
        self.assertEqual([(boot["marker_interval_cycles"], boot["cpi"]) for boot in profiled(bare)["boots"]], [(10, None)] * 2)
        none = [line for line in bare if not line.startswith("FV_TIMING")]
        self.assertEqual([boot["marker_interval_cycles"] for boot in profiled(none, {**RUN, "kernel_cycles": None})["boots"]],
                         [None, None])

    def test_an_interval_without_a_retirement_has_no_cpi(self):
        log = [*events(0, retire=(2, 25)), "FV_TIMING 0 1 10", "FV_PROFILE 0 1 10 1 0 0", "FV_TIMING 0 2 20",
               "FV_PROFILE 0 2 20 1 0 0", "FV_FINAL 0 00000005 00000000 00000000 1 2", "FV_SOC_DONE"]
        boot, = profiled(log, {**RUN, "rtl_observations": [{"retirements": 2, "dma": [], "accelerator": []}]})["boots"]
        self.assertEqual((boot["cpi"], boot["marker_interval_retired"], boot["dot4_issue_cycle_fraction"]), (None, 0, 0))

    def test_archived_run(self):
        """The totals of the archived log, each taken directly from its snapshots."""
        folder = ROOT / "evidence/k4-os-v1-20261207T054735Z-4afe0257"
        result = profiler.summarize(folder / "receipt.json")
        for boot in result["boots"]:
            self.assertEqual((boot["marker_interval_cycles"], boot["marker_interval_retired"], boot["retired_full_firmware"],
                              boot["marker_interval_dot4_occupied_cycles"]), (27669, 6861 - 2912, 6882, 12))

    def test_refusals(self):
        def without(start):
            index = next(index for index, line in enumerate(LOG) if line.startswith(start))
            return LOG[:index] + LOG[index + 1:]

        def swap(old, new):
            self.assertEqual(sum(old == line for line in LOG), 1, old)
            return [new if line == old else line for line in LOG]

        def observed(boot, **change):
            rows = [dict(row) for row in RUN["rtl_observations"]]
            rows[boot].update(change)
            return {**RUN, "rtl_observations": rows}

        def only(kind):
            """The log with one of the four sources of a profile."""
            return [line for line in LOG if not line.startswith("FV_PROFILE") or line.split()[0] == kind or line.endswith(kind)]

        for message, log, run in (
                *(("samples differ", only(kind), RUN) for kind in ("FV_PROFILE", "RETIRE", "DOT4_ISSUE", "DOT4_BUSY")),
                ("successful RTL run", LOG, {**RUN, "exit": 1}), ("successful RTL run", LOG, {**RUN, "rtl_observations": []}),
                ("boot index", LOG + ["FV_TIMING 2 1 5"], RUN), ("boot index", LOG + ["FV_DMA_READ -1 a 1"], RUN),
                ("ordered and unique", swap("FV_PROFILE_EVENT 0 5 RETIRE", "FV_PROFILE_EVENT 0 2 RETIRE"), RUN),
                ("ordered and unique", swap("FV_PROFILE_EVENT 0 2 RETIRE", "FV_PROFILE_EVENT 0 0 RETIRE"), RUN),
                ("completion marker", LOG[:-1], RUN), ("completion marker", LOG + ["FV_SOC_DONE"], RUN),
                ("retired count differs", LOG, observed(0, retirements=7)),
                ("retired count differs", LOG + ["FV_FINAL 1 0 0 0 1 6"], RUN),
                ("traffic count", without("FV_DMA_READ"), RUN), ("traffic count", without("FV_ACC_READ"), RUN),
                ("traffic count", LOG, observed(1, dma=[["write", 0, 0]])),
                ("single matched interval", without("FV_TIMING 0 2"), RUN),
                ("single matched interval", swap("FV_TIMING 0 2 20", "FV_TIMING 0 3 20"), RUN),
                ("RTL cycles differ", LOG, {**RUN, "kernel_cycles": [9]}),
                ("RTL cycles differ", swap("FV_TIMING 0 2 20", "FV_TIMING 0 2 10"), {**RUN, "kernel_cycles": [0]}),
                ("samples differ", without("FV_PROFILE 0 1"), RUN),
                ("samples differ", swap("FV_PROFILE 0 1 10 3 0 0", "FV_PROFILE 0 1 10 3 0"), RUN),
                ("samples differ", swap("FV_PROFILE 0 1 10 3 0 0", "FV_PROFILE 0 1 9 3 0 0"), RUN),
                ("samples differ", without("FV_PROFILE_EVENT 0 25"), RUN),
                ("samples differ", [line for line in LOG if not line.startswith("FV_TIMING")], RUN),
                ("cumulative snapshots", swap("FV_PROFILE 1 2 20 11 3 9", "FV_PROFILE 1 2 20 12 3 9"), RUN),
                ("cumulative snapshots", swap("FV_PROFILE 1 2 20 11 3 9", "FV_PROFILE 1 2 20 11 4 9"), RUN),
                ("occupancy differs", swap("FV_PROFILE 1 2 20 11 3 9", "FV_PROFILE 1 2 20 11 3 8"), RUN),
                ("missing DOT4 occupancy", [" ".join(line.split()[:6]) if line.startswith("FV_PROFILE ") else line
                                            for line in LOG], RUN)):
            with self.subTest(message), self.assertRaisesRegex(ValueError, message):
                profiled(log, run)
        with self.assertRaisesRegex(ValueError, "truncated RTL log line"):
            profiled(LOG, end="")
        with self.assertRaisesRegex(ValueError, "hash or completion"):
            profiled(LOG, digest="0" * 64)


HEADER = {"type": "header", "schema": "fault-v-trace/1", "target": "t", "contract_sha256": "a" * 64, "package_sha256": "b" * 64}
STEP = {"type": "commit", "seq": 0, "pc": 4, "insn": 5, "rd": 3, "write": True, "value": 7}
STORE = {"type": "commit", "seq": 1, "pc": 8, "insn": 5, "rd": 0, "write": False, "value": 0}
HALT = {"type": "halt", "seq": 2, "halt": [9, 0, 0], "output": {"gpio": 1}, "dma_transactions": [["read", 0, 1]],
        "accelerator_transactions": [["write", 0, 1]]}
TRACE = [HEADER, STEP, STORE, HALT]


class TraceTests(unittest.TestCase):
    def written(self, rows, end="\n"):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path = Path(folder.name) / "t.jsonl"
        path.write_bytes(("\n".join(row if isinstance(row, str) else json.dumps(row) for row in rows) + end).encode())
        return path

    def test_records(self):
        self.assertEqual(list(trace.read_records(self.written(TRACE), read_json)), TRACE)

    def test_refusals(self):
        def row(index, **change):
            rows = [dict(item) for item in TRACE]
            rows[index].update(change)
            return rows

        cases = [("trace header", row(0, **change)) for change in (
            {"type": "commit"}, {"schema": "fault-v-trace/2"}, {"target": 1}, {"contract_sha256": "A" * 64},
            {"package_sha256": None})] + [("trace header", [[], *TRACE[1:]])]
        cases += [("trace record sequence differs at 0", row(1, seq=value)) for value in (1, False, "0", None)]
        cases += [("trace record sequence differs at 1", [HEADER, STEP, STEP, HALT]), ("sequence differs", [HEADER, [], HALT])]
        cases += [("invalid retirement at 0", row(1, **change)) for change in (
            {"pc": 6}, {"pc": -4}, {"pc": 1 << 32}, {"pc": 4.0}, {"insn": True}, {"value": 1 << 32}, {"rd": 32}, {"rd": -1},
            {"rd": "3"}, {"write": 1}, {"write": False}, {"rd": 0})]
        cases += [("invalid retirement at 1", row(2, value=1)), ("invalid retirement at 1", row(2, write=True))]
        cases += [("invalid terminal", row(3, **change)) for change in (
            {"halt": None}, {"halt": [9, 0]}, {"halt": "abc"}, {"halt": [9, 0, -1]}, {"halt": [9, 0, True]}, {"halt": [9, 0, 1 << 32]},
            {"output": []}, {"output": {"gpio": -1}}, {"output": {"gpio": None}}, {"output": {"gpio": 1 << 32}},
            {"dma_transactions": None}, {"accelerator_transactions": {}})]
        cases += [(f"invalid {name}", row(3, **{name: [item]})) for name in ("dma_transactions", "accelerator_transactions")
                  for item in (5, "read", ["read", 0], ["move", 0, 1], ["read", -1, 0], ["read", 0, 1.0], ["read", 0, 1 << 32])]
        cases += [("no terminal record", TRACE[:-1]), ("extra, oversized", [*TRACE, HALT]), ("record type", row(1, type="x"))]
        for message, rows in cases:
            with self.subTest(message, rows=rows), self.assertRaisesRegex(ValueError, message):
                list(trace.read_records(self.written(rows), read_json))
        for rows, message in (([json.dumps(HEADER)], "truncated trace header"), (TRACE, "truncated trace record")):
            with self.subTest(message), self.assertRaisesRegex(ValueError, message):
                list(trace.read_records(self.written(rows, end=""), read_json))

    def test_length_limit(self):
        self.assertEqual(trace.RETIREMENTS, 1_000_000)
        with mock.patch.object(trace, "RETIREMENTS", 2):
            self.assertEqual(len(list(trace.read_records(self.written(TRACE), read_json))), 4)
        with mock.patch.object(trace, "RETIREMENTS", 1), self.assertRaisesRegex(ValueError, "invalid retirement at 1"):
            list(trace.read_records(self.written(TRACE), read_json))

    def test_comparison(self):
        left = self.written(TRACE)
        self.assertEqual(trace.compare(left, self.written(TRACE), read_json),
                         {"identity": HEADER, "equal": True, "first_difference": None})
        with self.assertRaisesRegex(ValueError, "identity differs"):
            trace.compare(left, self.written([{**HEADER, "target": "u"}, *TRACE[1:]]), read_json)
        changed = trace.compare(left, self.written([HEADER, STEP, {**STORE, "pc": 12}, {**HALT, "halt": [1, 0, 0]}]), read_json)
        self.assertEqual(changed["first_difference"], {"sequence": 1, "field": "pc", "left": STORE, "right": {**STORE, "pc": 12},
                                                       "preceding_equal": [STEP]})
        shorter = trace.compare(left, self.written([HEADER, STEP, {**HALT, "seq": 1}]), read_json)["first_difference"]
        self.assertEqual((shorter["sequence"], shorter["field"]), (1, "accelerator_transactions"))
        ended = trace.compare(self.written([HEADER, {**HALT, "seq": 0}]), self.written([HEADER, STEP, {**HALT, "seq": 1}]), read_json)
        self.assertEqual(ended["first_difference"]["sequence"], 0)
        with self.assertRaisesRegex(ValueError, "sequence differs"):                # both files are read to their end
            trace.compare(self.written([HEADER, STEP, {**STORE, "pc": 12}, {**HALT, "seq": 5}]), left, read_json)

    def test_first_differing_field(self):
        for left, right, field in (
                ({"a": 1}, {"b": 1}, "a"), ({"a": 1}, None, "$"), (None, {"a": 1}, "$"), ({"a": [1]}, {"a": 1}, "a"),
                ({"a": {}}, {"a": [1]}, "a"), ({"a": 1, "b": [1]}, {"a": 1, "b": {}}, "b"),
                ({"a": [1, {"b": 2}]}, {"a": [1, {"b": 3}]}, "a[1].b"), ({"a": [1]}, {"a": [1, 2]}, "a[1]"),
                ({"a": [1, 2]}, {"a": [1]}, "a[1]"), ({"a": {"c": 1}}, {"a": {"b": 1, "c": 1}}, "a.b")):
            self.assertEqual(trace.difference(left, right), field)


@unittest.skipUnless(waveform, "PyVCD is not installed")
class WaveformTests(unittest.TestCase):
    def read(self, text, signals=("top.sig",), limit=10_000, end_fs=None):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "w.vcd"
            path.write_bytes(text.encode("ascii"))
            return waveform.inspect(path, list(signals), limit, end_fs)

    def refused(self, message, *arguments, **options):
        with self.subTest(message), self.assertRaisesRegex(ValueError, message):
            self.read(*arguments, **options)

    def test_fixtures_of_the_command_line_run(self):
        for name, text, signal, expected in GOOD:
            result = self.read(text, [signal])
            self.assertEqual([(row["time_fs"], row["value"]) for row in result["changes"]], expected, name)
        for name, text, signal, message in BAD:
            self.refused(message, text, [signal], end_fs=4242 if name == "bad_end" else None)

    def test_result(self):
        text = fixture("$comment x $end\n#1\n$dumpoff\nx!\n$end\n#7\n$dumpon\n1!\n$end\nb1 %\n#9\n0!\n", "10 us",
                       "$var wire 1 ! sig $end\n$scope task in $end\n$var reg 2 % v [1:0] $end\n$var wire 1 & w [3] $end\n"
                       "$upscope $end")
        tick = 10**10
        self.assertEqual(self.read(text, ["top.sig", "top.in.v", "top.in.w[3]"], limit=3, end_fs=9 * tick), {
            "time_unit": "fs", "tick_fs": tick, "last_time_fs": 9 * tick,
            "signal_widths": {"top.sig": 1, "top.in.v": 2, "top.in.w[3]": 1},
            "changes": [{"time_fs": tick, "signal": "top.sig", "value": "x"}, {"time_fs": 7 * tick, "signal": "top.sig", "value": "1"},
                        {"time_fs": 7 * tick, "signal": "top.in.v", "value": "01"}],
            "omitted_changes": 1, "dump_controls": [{"time_fs": tick, "enabled": False}, {"time_fs": 7 * tick, "enabled": True}]})
        self.assertEqual(self.read(fixture("$dumpvars\n0!\n$end\n$dumpall\n0!\n$end\n"))["dump_controls"], [])
        for unit, scale in (("1 fs", 1), ("100 ms", 10**14), ("1 s", 10**15)):
            self.assertEqual(self.read(fixture("#3\n", unit))["last_time_fs"], 3 * scale)

    def test_limits(self):
        limits = "exceeds file, signal or output limits"
        text = fixture("1!\n")
        many = fixture("1!\n", variables="\n".join(f"$var wire 1 ! s{index} $end" for index in range(33)))
        names = [f"top.s{index}" for index in range(33)]
        self.assertEqual(len(self.read(many, names[:32])["changes"]), 32)
        for signals, limit, end_fs in ((names, 9, None), ([], 9, None), (["top.sig"] * 2, 9, None), (["top.sig"], 0, None),
                                       (["top.sig"], 10_001, None), (["top.sig"], 9, -1)):
            self.refused(limits, many if len(signals) > 2 else text, signals, limit, end_fs)
        self.assertEqual(self.read(text, limit=1, end_fs=0)["last_time_fs"], 0)
        size = 256 * 1024**2
        for bytes_, error in ((size, FileNotFoundError), (size + 1, ValueError)):
            path = mock.Mock(**{"stat.return_value.st_size": bytes_, "open.side_effect": FileNotFoundError})
            with self.assertRaises(error):
                waveform.inspect(path, ["a"], 1)
        nested = "$scope module m $end\n" * 256 + "$upscope $end\n" * 256
        self.read(fixture("", variables=nested.replace("$scope module m $end\n", "", 1).replace("$upscope $end\n", "", 1)
                          + "$var wire 1 ! sig $end"))
        self.refused("depth exceeds 256", fixture("", variables=nested + "$var wire 1 ! sig $end"))
        self.assertEqual(waveform.IDENTIFIERS, 100_000)
        wires = ["$var wire 1 ! sig $end", "$var wire 1 % a $end", "$var wire 1 & b $end"]
        with mock.patch.object(waveform, "IDENTIFIERS", 2):
            self.read(fixture("", variables="\n".join(wires[:2])))
            self.refused("identifier count exceeds 2", fixture("", variables="\n".join(wires)))
        gaps = "$dumpoff\n$end\n" * 10_000
        self.assertEqual(len(self.read(fixture(gaps))["dump_controls"]), 10_000)
        self.refused("too many VCD dump transitions", fixture(gaps + "$dumpon\n$end\n"))

    def test_refusals(self):
        self.refused("unsupported VCD timescale", fixture("", "1 as"))
        self.refused("unsupported VCD timescale", fixture("", "5 ns"))
        header = "unsupported or incomplete VCD header"
        self.refused(header, "$timescale 1 ns $end\n" + fixture(""))
        self.refused(header, "$upscope $end\n" + fixture(""))
        self.refused(header, "#1\n" + fixture(""))
        self.refused(header, fixture("").replace("$upscope $end\n", ""))
        self.refused("conflicting VCD alias widths", fixture("", variables="$var wire 1 ! sig $end\n$var wire 2 ! b $end"))
        ambiguous = "unsupported or ambiguous signal"
        self.refused(ambiguous, fixture("", variables="$var wire 1 ! sig $end\n$var wire 1 % sig $end"))
        for kind in ("realtime", "string", "event"):
            self.refused(ambiguous, fixture("", variables=f"$var {kind} 1 ! sig $end"))
        self.refused(ambiguous, fixture("", variables="$var wire 0 ! sig $end"))
        self.refused(ambiguous, fixture("", variables="$var wire 4097 ! sig $end"))
        self.read(fixture("", variables="$var wire 4096 ! sig $end"))
        two = "$var wire 2 ! sig $end"
        self.refused("value type differs", fixture("1!\n", variables=two))
        self.refused("value type differs", fixture("r1.5 !\n"))
        self.refused("value type differs", fixture("sabc !\n"))
        self.refused("unsupported states", fixture("u!\n"))
        self.refused("unsupported states", fixture("bu1 !\n", variables=two))
        unterminated = "unsupported VCD command or unterminated dump block"
        for body in ("$dumpvars\n#1\n$end\n", "$dumpvars\n$dumpon\n$end\n", "$end\n", "$scope module x $end\n"):
            self.refused(unterminated, fixture(body))
        self.refused("VCD parse error", fixture("?\n"))
        self.refused("truncated VCD", "$timescale 1 ns $end\n")
        for text, state in (("x", "xxxx"), ("z0", "zzz0"), ("1", "0001"), ("0x", "000x")):
            self.assertEqual(waveform.normalize(text, 4), state)
        for text in ("", "10101", "2"):
            with self.assertRaisesRegex(ValueError, "exceeds its width"):
                waveform.normalize(text, 4)


if __name__ == "__main__":
    unittest.main()
