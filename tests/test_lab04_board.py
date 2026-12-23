"""LAB04 extension and board run: refused contracts and images, what counts as the same run, and failures that stay visible."""
import ast
import copy
import hashlib
import io
import json
from pathlib import Path
import shutil
import sys
import tarfile
import tempfile
import unittest
from unittest import mock
import zlib

try:
    import numpy as np
except ModuleNotFoundError:
    raise unittest.SkipTest("numpy is not installed in this interpreter") from None

sys.path.insert(0, str(Path(__file__).resolve().parent))
import audit_lab04_board as board  # noqa: E402
import lab04_shell as shells  # noqa: E402
import run_lab04_bitstreams as bitstreams  # noqa: E402
import run_lab04_own as own  # noqa: E402
from lab04_shell import host  # noqa: E402

TRACE = [(0xf3000000, 100), (0xf4000000, 160), (1, 170)]
TEXT, DATA = np.arange(host.WORDS, dtype="<u4"), np.arange(host.WORDS, dtype="<u4") * 7


class Registers(host.Shell):
    """The registers of the shell in plain Python. faults: names of the errors to make."""
    def __init__(self, *faults, end=2 | 4):
        self.faults, self.end = faults, end
        self.memory, self.crc, self.count, self.address, self.index, self.running, self.looks = {}, 0, 0, 0, 0, 0, 0
        self.values = {}

    def write(self, address, value):
        value = int(value)
        self.values[address] = value
        if address == host.CTRL:
            self.running = value
            if not value:
                self.crc = self.count = 0
        elif address == host.BOOT_ADDR:
            self.address = value
        elif address == host.TRACE_INDEX:
            self.index = value

    def boot(self, words):
        for i, word in enumerate(words):
            if "lost word" in self.faults and i == 9:
                continue
            self.memory[self.address] = int(word)
            self.address, self.count = self.address + 4, self.count + 1
            self.crc = zlib.crc32(int(word).to_bytes(4, "little"), self.crc)

    def wait(self, limit):
        self.limit = limit
        return 0.5

    def read(self, address):
        if address == host.STAT:
            if not self.running:
                return 8 if "boot error" in self.faults else 0
            self.looks += 1
            return 1 | 9 << 8 | (self.end if self.looks > 3 else self.end & ~4)           # the halt output follows the end
        if address == host.TRACE_WORD:
            self.index += 1
            return TRACE[self.index - 1][0] ^ ("wrong trace" in self.faults)
        known = {host.ID: host.SHELL_ID, host.TAG: 0xB4, host.BOOT_COUNT: self.count, host.BOOT_CRC: self.crc,
                 host.TRACE_COUNT: len(TRACE), host.CYCLE_LO: 170, host.CYCLE_HI: 1, host.BAD_ACCESS: 0, host.STACK_LOW: 0x10003f00,
                 host.TRACE_CRC: zlib.crc32(np.array(TRACE, "<u4").tobytes())}
        return TRACE[self.index][1] if address == host.TRACE_CYCLE else known[address]


class Host(unittest.TestCase):
    def test_loads_runs_and_reads_back(self):
        shell = Registers()
        shell.identify(0xB4)
        result, trace = shell.run(TEXT, DATA, 0xf4000000, 0x10003000, 5000, True)
        self.assertEqual([shell.memory[a] for a in (0, 4, 0x3ffc, 0x10000000, 0x10003ffc)], [0, 1, 4095, 0, 4095 * 7])
        self.assertEqual((shell.values[host.LAST], shell.values[host.BSS_END], shell.limit, shell.running), (0xf4000000, 0x10003000, 5000, 0))
        self.assertEqual(trace.tolist(), [list(row) for row in TRACE])
        self.assertEqual(result, dict(done=True, halted=True, overflow=False, cause=9, cycles=(1 << 32) + 170, bad_access=0,
                                      stack_low=0x10003f00, seconds=0.5))

    def test_the_board_can_read_the_program(self):
        ast.parse(Path(host.__file__).read_text(encoding="utf8"), feature_version=(3, 6))         # Python of the PYNQ image

    def test_a_run_that_does_not_end_is_reported(self):
        self.assertFalse(Registers(end=0).run(TEXT, DATA, 0, 0, 1, True)[0]["done"])
        self.assertTrue(Registers(end=2 | 16).run(TEXT, DATA, 0, 0, 1, False)[0]["overflow"])

    def test_refuses_another_shell_and_a_damaged_transfer(self):
        with self.assertRaisesRegex(RuntimeError, "wrong shell"):
            Registers().identify(0xB5)
        for fault, message in (("lost word", "the image did not arrive"), ("boot error", "the image did not arrive"),
                               ("wrong trace", "not read back correctly")):
            with self.subTest(fault), self.assertRaisesRegex(RuntimeError, message):
                Registers(fault).run(TEXT, DATA, 0, 0, 1, True)


class BoardProgram(unittest.TestCase):
    """host.py from the plan to its records, with the registers of this file in place of the board."""
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()             # host.py resolves its own place
        text, data, stream = np.arange(5, dtype="<u4"), np.arange(9, dtype="<u4"), np.arange(4, dtype="<u4") + 77
        for config in ("B4", "B5"):
            np.savez_compressed(self.root / f"{config}.npz", t=text, d=data, x=stream)
        memory = np.zeros(host.WORDS, "<u4")
        memory[:9], memory[3:7] = data, stream
        whole = np.full(host.WORDS, 7, "<u4")
        whole[:5] = text
        self.digest = hashlib.sha256(whole.tobytes() + memory.tobytes()).hexdigest()
        self.memory = [*whole.tolist(), *memory.tolist()]
        (self.root / "s.bit").write_bytes(b"bits")
        run = dict(text="t", data="d", stream="x", stream_at=3, last=TRACE[1][0], bss_end=0x10003000, limit=99)
        self.plan = dict(builds=[dict(bitstream="s.bit", tag=0xB4, mhz=50, fill=7, stops=True, configs=["B4", "B5"])],
                         runs={c: [run | dict(key=f"{c}_{i}", memory_sha256=self.digest) for i in range(3)] for c in ("B4", "B5")})
        self.plan["files"] = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in self.root.iterdir()}

    def program(self, *arguments, shell=None):
        (self.root / "plan.json").write_text(json.dumps(self.plan))
        self.shell = shell or Registers()
        self.shell.mhz = 50.0
        with mock.patch.object(host, "BoardShell", return_value=self.shell) as made, mock.patch.object(host, "__file__", str(self.root / "host.py")), \
                mock.patch.object(sys, "argv", ["host.py", str(self.root / "out"), *arguments]), mock.patch("builtins.print") as shown:
            (self.root / "host.py").write_bytes(b"program")
            host.main()
        made.assert_called_once_with(self.root / "s.bit", 50)
        return [call.args for call in shown.call_args_list]

    def record(self, config):
        return json.loads((self.root / "out" / f"{config}.json").read_bytes())

    def test_every_run_is_recorded(self):
        shown = self.program()
        for config in ("B4", "B5"):
            record = self.record(config)
            self.assertEqual(list(record["runs"]), [f"{config}_{i}" for i in range(3)])
            self.assertTrue(all(row["done"] for row in record["runs"].values()))
            with np.load(self.root / "out" / f"{config}.traces.npz") as traces:
                self.assertEqual(traces[f"{config}_2"].tolist(), [list(row) for row in TRACE])
            self.assertEqual(record["traces_sha256"], hashlib.sha256((self.root / "out" / f"{config}.traces.npz").read_bytes()).hexdigest())
            self.assertEqual((record["bitstream_sha256"], record["plan_sha256"], record["host_sha256"], record["clock_mhz"], record["tag"]),
                             (hashlib.sha256(b"bits").hexdigest(), hashlib.sha256((self.root / "plan.json").read_bytes()).hexdigest(),
                              hashlib.sha256(b"program").hexdigest(), 50.0, 0xB4))
        self.assertEqual([self.shell.memory[4 * i] for i in range(host.WORDS)] + [self.shell.memory[0x10000000 + 4 * i] for i in range(host.WORDS)],
                         self.memory)
        self.assertEqual([row[:4] for row in shown], [("B4", 3, "runs,", 0), ("B5", 3, "runs,", 0)])

    def test_only_the_named_configurations(self):
        self.program("--only", "B5")
        self.assertEqual(sorted(p.name for p in (self.root / "out").iterdir()), ["B5.json", "B5.traces.npz"])

    def test_a_failed_run_stays_in_the_record(self):
        self.plan["runs"]["B4"][1]["memory_sha256"] = "0" * 64
        shown = self.program()
        rows = self.record("B4")["runs"]
        self.assertEqual((rows["B4_1"], rows["B4_0"]["done"], rows["B4_2"]["done"]),
                         (dict(error="RuntimeError: the image is not the one that was simulated"), True, True))
        self.assertEqual((shown[0][3], shown[0][-1], shown[1][3]), (1, ["B4_1"], 0))

    def test_a_run_without_an_end_is_counted(self):
        self.assertEqual([row[3] for row in self.program(shell=Registers(end=0))], [3, 3])

    def test_refuses_a_file_that_the_plan_does_not_name(self):
        (self.root / "s.bit").write_bytes(b"other")
        with self.assertRaisesRegex(SystemExit, "s.bit is not the file of the plan"):
            self.program()
        self.assertFalse((self.root / "out").exists())

    def test_refuses_another_shell_or_clock(self):
        self.plan["builds"][0]["tag"] = 0xB5
        with self.assertRaisesRegex(RuntimeError, "wrong shell"):
            self.program()
        pynq, ps = mock.MagicMock(), mock.MagicMock()
        ps.Clocks.fclk0_mhz = 49.0
        with mock.patch.dict(sys.modules, {"pynq": pynq, "pynq.ps": ps}), mock.patch.object(host, "board_registers"):
            with self.assertRaisesRegex(RuntimeError, "the clock is 49.0 MHz, wanted 50"):
                host.BoardShell("s.bit", 50)
            self.assertEqual(host.BoardShell("s.bit", 49.2).mhz, 49.0)

    def test_waits_until_done_or_for_the_time_of_the_limit(self):
        shell = host.BoardShell.__new__(host.BoardShell)
        shell.mhz, looks, clock = 50.0, iter([1, 1, 3]), iter(range(100))
        with mock.patch.object(host.time, "sleep"), mock.patch.object(host.time, "perf_counter", lambda: next(clock)):
            shell.read = lambda _: next(looks)
            self.assertEqual(shell.wait(50e6 * 10), 3)
            shell.read = lambda _: 1
            self.assertEqual(shell.wait(50e6 * 2), 4)             # two seconds for the limit and one more


def log(config="B0", shift=0):
    result = dict(done=True, halted=True, cause=9, cycles=170, bad_access=0, stack_low=0x10003f00)
    trace = np.array([(word, cycle + shift) for word, cycle in TRACE], "<u4")
    return shells.text_log(config, result, trace, [5000 + cycle for _, cycle in TRACE], 0x10003000)


class SameRun(unittest.TestCase):
    def test_words_cycles_end_and_stack_count(self):
        whole = log()
        self.assertTrue(own.same_run(whole, whole.replace("PORT 100 51000", "PORT 100 42")))      # another start of the clock
        for old, new in (("PORT 160", "PORT 161"), ("f4000000", "f4000001"), ("PORT 170 51700 00000001\n", ""), ("cause=9", "cause=2"),
                         ("status=1", "status=0"), ("10003f00", "10003e00"), ("STACK", "TIMEOUT\nSTACK")):
            with self.subTest(new=new):
                self.assertIn(old, whole)
                self.assertFalse(own.same_run(whole.replace(old, new), whole))
        self.assertFalse(own.same_run("", ""))

    def test_first_of_the_fastest_thresholds_wins(self):
        item = dict(model="m", hop=1, hops=5)
        speed = dict(zip(own.THRESHOLDS, (30, 20, 20, 25, 40, 50, 60, 70)))
        logs = {f"B2_m_1_tune_{t.replace(',', '-')}": t for t in own.THRESHOLDS}
        with mock.patch.object(own.pilot, "expected"), mock.patch.object(own.pilot, "stream"), \
                mock.patch.object(own, "warm_median", lambda levels, _: speed[levels]):
            self.assertEqual(own.choose([item], logs), {"m_1": "0,0,0"})


class Contract(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        (self.root / "contracts").mkdir()
        (self.root / "locked.py").write_bytes(b"x")
        self.contract = dict(lab04_registration_sha256="b" * 64, locked_files={"locked.py": hashlib.sha256(b"x").hexdigest()})
        self.path = self.root / "contracts/lab04_extension.json"
        self.path.write_text(json.dumps(self.contract))

    def extension(self, committed=None, base="b" * 64):
        done = mock.Mock(stdout=self.path.read_bytes() if committed is None else committed)
        with mock.patch.object(own, "ROOT", self.root), mock.patch.object(own.subprocess, "run", return_value=done), \
                mock.patch.object(own.lab, "registration", return_value=({"units": []}, base, "approval")):
            return own.extension()

    def test_needs_the_committed_contract_and_its_files(self):
        self.assertEqual(self.extension()[0], self.contract)
        with self.assertRaisesRegex(ValueError, "another LAB04 registration"):
            self.extension(base="c" * 64)
        with self.assertRaisesRegex(ValueError, "not committed"):
            self.extension(committed=b"")
        (self.root / "locked.py").write_bytes(b"y")
        with self.assertRaisesRegex(ValueError, "locked.py changed after the registration"):
            self.extension()

    def test_nothing_runs_without_the_contract(self):
        with mock.patch.object(own, "ROOT", self.root), mock.patch.object(own, "extension", side_effect=ValueError("not committed")), \
                mock.patch.object(own, "run_registered") as run, mock.patch.object(own.registered, "test_streams") as streams, \
                mock.patch.object(sys, "argv", ["own", "--run"]), self.assertRaisesRegex(ValueError, "not committed"):
            own.main()
        run.assert_not_called()
        streams.assert_not_called()
        self.assertFalse((self.root / "evidence").exists())

    def test_exactly_one_complete_lab04_run(self):
        def add(name, code, digest="b" * 64):
            folder = self.root / "evidence" / name
            folder.mkdir(parents=True)
            with tarfile.open(folder / "traces.tar.gz", "w:gz") as tar:
                for member in ("B3_m_32_9.log", "B3_m_32_tune.log"):
                    info = tarfile.TarInfo(member)
                    tar.addfile(info)
            (folder / "receipt.json").write_text(json.dumps(dict(exit=code, registration_sha256=digest, files={
                "traces.tar.gz": hashlib.sha256((folder / "traces.tar.gz").read_bytes()).hexdigest()})))
            return folder
        with mock.patch.object(own, "ROOT", self.root):
            add("lab04-registered-1", 1)
            add("lab04-registered-2", 0, "c" * 64)
            with self.assertRaisesRegex(ValueError, "0 complete runs"):
                own.registered_traces("b" * 64)
            good = add("lab04-registered-3", 0)
            self.assertEqual(own.registered_traces("b" * 64), {"B3_m_32_9": ""})
            (good / "traces.tar.gz").write_bytes(b"other")
            with self.assertRaisesRegex(ValueError, "traces of the LAB04 run changed"):
                own.registered_traces("b" * 64)
            add("lab04-registered-4", 0)
            with self.assertRaisesRegex(ValueError, "2 complete runs"):
                own.registered_traces("b" * 64)


class RealContract(unittest.TestCase):
    def test_matches_the_pilot_and_the_files(self):
        reg = json.loads((own.ROOT / "contracts/lab04_extension.json").read_bytes())
        base, digest, _ = own.lab.registration(approved=False)
        pilot = own.ROOT / "evidence" / reg["pilot"]
        receipt, found = (json.loads((pilot / name).read_bytes()) for name in ("receipt.json", "audit.json"))
        self.assertEqual((reg["lab04_registration_sha256"], receipt["part"], receipt["exit"], receipt["test_fold_opened"]), (digest, "pilot", 0, False))
        self.assertEqual((reg["b2_thresholds"], len(found["same_as_the_testbench"])), (found["thresholds"], 3 * len(base["cells"])))
        self.assertEqual({c: v["flags"] for c, v in reg["cores"].items()}, {c: shells.CONFIGS[c][1] for c in own.CORES})
        self.assertIn(reg["primary"][1:], [cell[:2] for cell in base["cells"]])
        self.assertEqual(reg["board"]["configs"], list(board.CONFIGS))
        self.assertLessEqual({"run_lab04_own.py", "lab04_shell.py", "host.py", "shell.sv", "harness.cpp"}, {Path(p).name for p in reg["locked_files"]})
        for path, pin in reg["locked_files"].items():
            with self.subTest(path):
                self.assertEqual(hashlib.sha256((own.ROOT / path).read_bytes()).hexdigest(), pin)
                self.assertEqual(receipt["scripts"].get(Path(path).name, pin), pin)          # the pilot ran with the same files


class BoardAudit(unittest.TestCase):
    """Two runs for each configuration, as host.py writes them."""
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.plan = dict(files={"s.bit": "bit"}, builds=[dict(bitstream="s.bit", tag=7, mhz=50, configs=list(board.CONFIGS))],
                         runs={c: [dict(key=f"{c}_m_32_{u}", bss_end=0x10003000) for u in (9, 38)] for c in board.CONFIGS})
        self.simulated = {f"{c}_m_32_{u}": ({}, log(c)) for c in board.CONFIGS for u in (9, 38)}
        self.write()

    def write(self, trace=TRACE, **changes):
        for config in board.CONFIGS:
            np.savez_compressed(self.folder / f"{config}.traces.npz", **{f"{config}_m_32_{u}": np.array(trace, "<u4") for u in (9, 38)})
            row = dict(done=True, halted=config != "B5", overflow=False, cause=9, cycles=170, bad_access=0, stack_low=0x10003f00, seconds=1)
            record = dict(config=config, bitstream_sha256="bit", tag=7, plan_sha256="plan", host_sha256="host", clock_mhz=50.0,
                          traces_sha256=hashlib.sha256((self.folder / f"{config}.traces.npz").read_bytes()).hexdigest(),
                          runs={f"{config}_m_32_{u}": row | changes.get("row", {}) for u in (9, 38)})
            record.update({k: v for k, v in changes.items() if k != "row"})
            (self.folder / f"{config}.json").write_text(json.dumps(record))

    def logs(self):
        return board.board_logs(self.folder, self.plan, "plan", "host")[0]

    def test_equal_runs_and_controls(self):
        logs = self.logs()
        self.assertEqual(board.compare(logs, self.simulated), {})
        board.controls(logs, self.simulated)

    def test_every_difference_is_named(self):
        for name, change in {"cycle": dict(trace=[(w, c + (w == 0xf4000000)) for w, c in TRACE]), "word": dict(trace=[(w ^ 2, c) for w, c in TRACE]),
                             "missing": dict(trace=TRACE[1:]), "no end": dict(row=dict(done=False)), "overflow": dict(row=dict(overflow=True)),
                             "stack": dict(row=dict(stack_low=0x10003e00)), "bad access": dict(row=dict(bad_access=1)),
                             "total": dict(row=dict(cycles=171)), "error": dict(row=dict(error="RuntimeError: x"))}.items():
            with self.subTest(name):
                self.write(**change)
                self.assertEqual(set(board.compare(self.logs(), self.simulated)), set(self.simulated))

    def test_refuses_records_of_another_plan(self):
        for name, change in {"bitstream": dict(bitstream_sha256="x"), "tag": dict(tag=8), "plan": dict(plan_sha256="x"), "host": dict(host_sha256="x"),
                             "traces": dict(traces_sha256="x")}.items():
            with self.subTest(name), self.assertRaisesRegex(ValueError, "does not belong to this plan"):
                self.write(**change)
                self.logs()
        self.write(clock_mhz=25.0)
        with self.assertRaisesRegex(ValueError, "clock 25.0 MHz"):
            self.logs()
        self.write(runs={})
        with self.assertRaisesRegex(ValueError, "other runs than planned"):
            self.logs()
        self.write()
        with self.assertRaisesRegex(ValueError, "other runs"):
            board.compare(self.logs(), dict(list(self.simulated.items())[1:]))

    def test_controls_notice_a_comparison_that_sees_nothing(self):
        with mock.patch.object(board, "compare", return_value={}), self.assertRaisesRegex(ValueError, "was not noticed"):
            board.controls(self.logs(), self.simulated)


    def test_the_whole_audit_and_what_it_refuses(self):
        root = self.folder / "root"
        run, bits = root / "evidence/run", root / "evidence/bits"
        run.mkdir(parents=True), bits.mkdir()
        good = dict(complete=True, exact_hops=5, comparisons=["x"])
        reg = dict(locked_files={"tests/lab04_board/host.py": "host"})

        def write(simulated={}, build={}, built=0, plan={}, traces=self.simulated, images="image "):
            with tarfile.open(run / "traces.tar.gz", "w:gz") as tar:
                for key, (_, text) in traces.items():
                    info = tarfile.TarInfo(key + ".log")
                    info.size = len(text)
                    tar.addfile(info, io.BytesIO(text.encode()))
            (run / "runs.json").write_text(json.dumps({key: dict(memory_sha256=images + key) for key in traces}))
            receipt = dict(exit=0, part="run", extension_sha256="contract", files={
                name: hashlib.sha256((run / name).read_bytes()).hexdigest() for name in ("runs.json", "traces.tar.gz")})
            (run / "receipt.json").write_text(json.dumps(receipt | simulated))
            (bits / "receipt.json").write_text(json.dumps(dict(exit=built, shells={"s": dict(bitstream_sha256="bit", usable=True) | build})))
            planned = {c: [r | dict(memory_sha256="image " + r["key"]) for r in rows] for c, rows in self.plan["runs"].items()}
            return self.plan | dict(extension_sha256="contract", simulated="run", bitstreams="bits", runs=planned) | plan

        def audit(first=good, second=good, **changes):
            plan = write(**changes)
            with mock.patch.object(board, "ROOT", root), mock.patch.object(own, "extension", return_value=(reg, {}, "contract")), \
                    mock.patch.object(own.registered, "test_streams"), mock.patch.object(own.registered, "b10_records"), \
                    mock.patch.object(own.registered, "audit", return_value=first) as rows, mock.patch.object(own, "audit", return_value=second):
                result = board.audit(self.folder, plan, "plan")
            self.assertEqual({row["status"] for row in rows.call_args.args[1].values()}, self.states)
            return result
        self.states = {"OK"}
        result = audit()
        self.assertEqual((result["complete"], result["runs"], result["status_writes"], result["exact_hops"], result["comparisons"]),
                         (True, 12, 12 * len(TRACE), 10, ["x", "x"]))
        self.assertFalse(audit(first=good | dict(complete=False))["complete"])
        self.assertFalse(audit(second=good | dict(complete=False))["complete"])
        for name, change, message in (
                ("contract", dict(plan=dict(extension_sha256="x")), "another contract"), ("bitstream", dict(build=dict(bitstream_sha256="x")), "bitstreams are not"),
                ("timing", dict(build=dict(usable=False)), "bitstreams are not"), ("image", dict(images="x"), "another image"),
                ("failed build", dict(built=1), "bitstreams are not"),
                ("pilot", dict(simulated=dict(part="pilot")), "another simulated run"), ("failed", dict(simulated=dict(exit=1)), "another simulated run"),
                ("other contract", dict(simulated=dict(extension_sha256="x")), "another simulated run"),
                ("files", dict(simulated=dict(files={"runs.json": "x", "traces.tar.gz": "x"})), "of the simulated run changed")):
            with self.subTest(name), self.assertRaisesRegex(ValueError, message):
                audit(**change)
        self.write(row=dict(error="RuntimeError: x"))
        self.states = {"ERROR"}
        result = audit()
        self.assertEqual((result["complete"], len(result["runs_that_differ"])), (False, 12))


    def test_archives_the_records_and_verifies_them_again(self):
        root = self.folder / "root"
        (root / "evidence").mkdir(parents=True)
        (self.folder / "plan.json").write_text("{}")
        result = dict(complete=True, runs=6, status_writes=18, runs_that_differ={}, exact_hops=5, comparisons=[])

        def main(*arguments, found=result):
            with mock.patch.object(board, "ROOT", root), mock.patch.object(board, "audit", return_value=found), mock.patch("builtins.print"), \
                    mock.patch.object(sys, "argv", ["audit", *map(str, arguments)]), mock.patch.object(sys, "stderr"):
                return board.main()
        new = ["--receipts", self.folder, "--bundle", self.folder, "--approval", "核准"]
        self.assertEqual(main(*new), 0)
        folder, = (root / "evidence").iterdir()
        receipt = json.loads((folder / "receipt.json").read_bytes())
        self.assertEqual((receipt["exit"], receipt["owner_approval"], len(receipt["files"])), (0, "核准", 2 * 6 + 2))
        self.assertEqual(main("--verify", folder), 0)
        with self.assertRaisesRegex(ValueError, "another result"):
            main("--verify", folder, found=result | dict(runs=5))
        (folder / "board/B0.json").write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "receipt or file hashes"):
            main("--verify", folder)
        shutil.rmtree(folder)
        self.assertEqual(main(*new, found=result | dict(complete=False)), 1)
        folder, = (root / "evidence").iterdir()
        self.assertEqual(json.loads((folder / "receipt.json").read_bytes())["exit"], 1)
        self.assertEqual(main("--verify", folder, found=result | dict(complete=False)), 1)
        moved = folder.rename(folder.with_name("lab04-board-other"))
        with self.assertRaisesRegex(ValueError, "receipt or file hashes"):
            main("--verify", moved)
        for missing in range(0, 6, 2):
            with self.subTest(missing=new[missing]), self.assertRaises(SystemExit):
                main(*new[:missing], *new[missing + 2:])


class Bitstreams(unittest.TestCase):
    def test_every_limit_counts(self):
        good = dict(setup_slack_ns=0.1, hold_slack_ns=0.01, setup_failing=0, hold_failing=0, drc_errors=0, routing_errors=0)
        self.assertTrue(bitstreams.usable(good))
        for key, value in dict(setup_slack_ns=-0.001, hold_slack_ns=-0.001, setup_failing=1, hold_failing=1, drc_errors=1, routing_errors=1).items():
            with self.subTest(key):
                self.assertFalse(bitstreams.usable(copy.copy(good) | {key: value}))


if __name__ == "__main__":
    unittest.main()
