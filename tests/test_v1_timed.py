"""The clocked v1 model. Expected cycles are worked out by hand from the RTL rules in v1_timed; r is the request cycle
of the store that starts a job. Seven cycles after an instruction begins, its data request leaves."""
import json
import sys
import unittest

from fv import ROOT, load_profile, sha
from o01_rtl import RUNS, archive

sys.path[:0] = [str(ROOT / "packages/fault-sim"), str(ROOT / "packages/fault-sdk")]
from core import run as run_functional  # noqa: E402
from firmware import inspect  # noqa: E402
from soc import LabInput, WordBus  # noqa: E402
from v1_cycles import FROZEN, VALIDATED, predict, timeline  # noqa: E402
from v1_timed import COMPARED, Spent, TimedBus, fixed_cycles, report, run, windows  # noqa: E402

PROFILE, LOCK = load_profile("fv1-asic-core")
EBREAK, FENCE, NOP = 0x00100073, 0x0000000F, 0x00000013
DATA, IO, ACC, DMA = 1, 2, 3, 4         # registers that hold the base addresses
BASES = {DATA: 0x10000000, IO: 0x20000000, ACC: 0x20000400, DMA: 0x20000300}
SRC_A, SRC_B, DST, COUNT, STATUS, PROGRESS = (PROFILE["mmio"]["job_offsets"][name] for name in
                                              ("src_a", "src_b", "dst", "count", "status", "progress"))
UART, UART_STATUS, GPIO = (PROFILE["mmio"][name] - BASES[IO] for name in ("uart_data", "uart_status", "gpio_out"))


def lui(rd, value):
    return (value + 0x800 & 0xFFFFF000) | rd << 7 | 0x37


def addi(rd, rs, value):
    return (value & 0xFFF) << 20 | rs << 15 | rd << 7 | 0x13


def load(rd, base, offset):
    return offset << 20 | base << 15 | 2 << 12 | rd << 7 | 0x03


def store(rs, base, offset):
    return offset >> 5 << 25 | rs << 20 | base << 15 | 2 << 12 | (offset & 31) << 7 | 0x23


def set_register(rd, value):
    return [lui(rd, value), addi(rd, rd, value & 0xFFF)]


def job(base, **registers):
    """Set the registers of an engine; the returned program ends just before the start."""
    code = []
    for offset, value in registers.items():
        code += [*set_register(9, value), store(9, base, {"a": SRC_A, "b": SRC_B, "dst": DST, "count": COUNT}[offset])]
    return code


class TimedTests(unittest.TestCase):
    def execute(self, code, words=16, **options):
        """Run after a prologue that writes `words` words at DATA. Returns the retirement cycle of every instruction."""
        prologue = [item for register, value in BASES.items() for item in set_register(register, value)]
        prologue += [store(DATA, DATA, 4 * i) for i in range(words)] + [addi(8, 0, 1)]
        self.bus = TimedBus(PROFILE, uart_clocks_per_bit=16, **options)
        retired = []
        _, self.halt = run(prologue + code + [EBREAK], self.bus, retire=lambda cycle, commit: retired.append((cycle, commit)))
        self.values = [commit[3] for _, commit in retired[len(prologue):]]
        return [cycle for cycle, _ in retired[len(prologue):]]

    def test_the_same_edges_as_the_model_that_rtl_confirmed(self):
        held = json.loads((ROOT / "evidence/o01-holdout-20261213-01/receipt.json").read_bytes())["programs"]
        folders = [archive(name) for name in RUNS] + [ROOT / "evidence" / item["archive"] for item in held]
        self.assertEqual(len(folders), len(FROZEN | VALIDATED))
        for folder in folders:
            with self.subTest(package=folder.name):
                raw = (folder / "app/firmware.fvp").read_bytes()
                self.assertIn(sha(raw), FROZEN | VALIDATED)
                manifest, rom = inspect(raw, PROFILE, LOCK)
                words = [int.from_bytes(rom[i:i + 4], "little") for i in range(0, len(rom), 4)]
                plain, timed, edges, commits = WordBus(PROFILE), TimedBus(PROFILE), [], []
                expected, halt = run_functional(words, plain, base=manifest["entry"], max_steps=200000)

                def retire(cycle, commit):
                    edges.append(cycle)
                    commits.append(commit)
                self.assertEqual(run(words, timed, base=manifest["entry"], max_steps=200000, retire=retire),
                                 (len(expected), halt))
                self.assertEqual(commits, expected)
                self.assertEqual(edges, [cycle for cycle, _ in timeline(expected, plain.mmio)])
                self.assertEqual(report(timed, sha(raw)), predict(expected, plain.mmio, sha(raw)))

    def test_accurate_names_only_packages_that_rtl_confirmed(self):
        rtl = json.loads((ROOT / "evidence/v1-timed-rtl-20261222T222454Z-73c72555/receipt.json").read_bytes())
        logs = {row["run"]: row for row in json.loads(
            (ROOT / "evidence/v1-timed-audit-20261222T222943Z-c0f9d5a3/logs.json").read_bytes())}
        confirmed = {row["package_sha256"] for row in rtl["networks"].values() if not row["differences"]}
        for name, row in logs.items():
            if name.startswith("k8-scenario-b-gpio-") and not row["differences"]:
                confirmed.add(json.loads((ROOT / "evidence" / name / "receipt.json").read_bytes())["package_sha256"])
        self.assertEqual((rtl["exit"], len(confirmed)), (0, 8))
        self.assertEqual(COMPARED, confirmed)
        self.assertFalse(COMPARED & (FROZEN | VALIDATED))
        for package, model in ((min(COMPARED), "accurate"), (min(VALIDATED), "accurate"), ("0" * 64, "estimated")):
            self.assertEqual(report(TimedBus(PROFILE), package)["model"], model)

    def test_a_dot_job_takes_seven_cycles_per_word(self):
        # STATUS reads done from r + 7n + 7 on. The polls come at r + 8, r + 29, r + 50, ...: 21 cycles per turn.
        loop = [load(5, ACC, STATUS), addi(6, 5, -2), 0xFE031CE3]     # bne x6, x0, back to the load
        for count, polls in ((1, 2), (3, 2), (4, 3), (6, 3), (7, 4), (16, 7)):
            with self.subTest(words=count):
                setup = job(ACC, a=0x10000000, b=0x10000040, dst=0x10000100, count=count)
                edges = self.execute([*setup, store(8, ACC, 0), *loop, load(7, DATA, 0x100)], words=32)
                started = edges[len(setup)] - 1
                self.assertEqual(self.halt[0], 9)
                self.assertEqual(edges[-1] - started, 1 + 21 * polls + 10)
                self.assertEqual(self.bus.busy_cycles, {"dma": 0, "accelerator": 7 * count + 6})
                self.assertEqual(self.values[-1], count * (16 * 16))              # each word is 0x10000000

    def test_a_dma_job_takes_six_cycles_per_word(self):
        loop = [load(5, DMA, STATUS), addi(6, 5, -2), 0xFE031CE3]
        for count in (1, 5, 16):
            with self.subTest(words=count):
                setup = job(DMA, a=0x10000000, dst=0x10010000, count=count)
                self.execute([*setup, store(8, DMA, 0), *loop])
                self.assertEqual((self.halt[0], self.bus.busy_cycles), (9, {"dma": 6 * count, "accelerator": 0}))
                self.assertEqual(self.bus.memory.read(0x10010000 + 4 * count - 4), 0x10000000)

    def test_progress_counts_finished_words(self):
        # Word i is counted from r + 11 + 7i on. The reads come at r + 8, r + 17, r + 26 and r + 35.
        setup = job(ACC, a=0x10000000, b=0x10000020, dst=0x10000100, count=8)
        self.execute([*setup, store(8, ACC, 0), *[load(5, ACC, PROGRESS)] * 4])
        self.assertEqual(self.values[-4:], [0, 1, 3, 4])
        # DMA counts word i from r + 7 + 6i on, when its write is answered.
        setup = job(DMA, a=0x10000000, dst=0x10010000, count=8)
        self.execute([*setup, store(8, DMA, 0), *[load(5, DMA, PROGRESS)] * 3])
        self.assertEqual(self.values[-3:], [1, 2, 4])

    def test_cpu_and_engine_share_the_port(self):
        setup = job(ACC, a=0x10000000, b=0x1000000C, dst=0x10000100, count=3)
        wait = [NOP] * 8 + [load(5, ACC, STATUS)]
        begin = len(setup)
        # Reads of words 0 to 2 are accepted at r+1, r+4 | r+8, r+11 | r+15, r+18, the result at r+25.
        alone = self.execute([*setup, store(8, ACC, 0), *wait])
        self.assertEqual((alone[begin + 1] - alone[begin], self.bus.port_wait, self.bus.busy_cycles["accelerator"]), (6, 0, 27))
        # A load in r+8 meets the second word. The engine had the last turn, so the CPU goes first: the engine loses 3.
        edges = self.execute([*setup, store(8, ACC, 0), load(7, DATA, 0x20), *wait])
        self.assertEqual((edges[begin + 1] - edges[begin], self.bus.port_wait, self.bus.busy_cycles["accelerator"]), (10, 0, 30))
        # A load in r+13 waits one cycle for the read of r+11; the third word starts at r+17 instead of r+15.
        edges = self.execute([*setup, store(8, ACC, 0), FENCE, load(7, DATA, 0x20), *wait])
        self.assertEqual((edges[begin + 2] - edges[begin + 1], self.bus.port_wait, self.bus.busy_cycles["accelerator"]), (11, 1, 29))
        # An access to a device does not use the port.
        edges = self.execute([*setup, store(8, ACC, 0), store(8, IO, GPIO), *wait])
        self.assertEqual((edges[begin + 1] - edges[begin], self.bus.port_wait, self.bus.busy_cycles["accelerator"]), (8, 0, 27))

    def test_both_engines_take_turns(self):
        # DMA starts in r, DOT4 in r + 8. Accepted requests, D = DMA, A = DOT4:
        # D r+1 r+4 r+7 | A r+10 | D r+13 | A r+16 | D r+19 | A r+22 | D r+25 | A r+28 | D r+31 r+34 | A r+37 (result)
        setup = [*job(DMA, a=0x10000000, dst=0x10010000, count=4), *job(ACC, a=0x10000010, b=0x10000018, dst=0x10000100, count=2)]
        self.execute([*setup, store(8, DMA, 0), store(8, ACC, 0), *[NOP] * 9, load(5, DMA, STATUS), load(6, ACC, STATUS)])
        self.assertEqual(self.values[-2:], [2, 2])
        self.assertEqual(self.bus.busy_cycles, {"dma": 36, "accelerator": 31})

    def test_a_running_job_protects_its_registers_and_memory(self):
        setup = [*job(ACC, a=0x10000000, b=0x10000020, dst=0x10000100, count=8), store(8, ACC, 0)]
        for access, cause in ((store(8, ACC, SRC_B), 7), (load(5, DATA, 0), 6), (store(5, DATA, 0x3C), 7), (load(5, DATA, 0x100), 6)):
            with self.subTest(access=hex(access)):
                self.execute([*setup, access])
                self.assertEqual(self.halt[0], cause)
                self.execute([*setup, *[NOP] * 9, access])                      # requested in r + 62, the last busy cycle
                self.assertEqual(self.halt[0], cause)
                self.execute([*setup, *[NOP] * 5, *[FENCE] * 5, access])        # r + 63
                self.assertEqual(self.halt[0], 9)

    def test_a_refused_job_does_not_run(self):
        setup = job(ACC, a=0x10000000, b=0x10000021, dst=0x10000100, count=8)
        self.execute([*setup, store(8, ACC, 0), load(5, ACC, STATUS), store(8, ACC, SRC_B)])
        self.assertEqual((self.halt[0], self.values[-2], self.bus.busy_cycles["accelerator"]), (9, 6 | 2 << 8, 0))
        self.execute([*setup, store(8, ACC, 0), *[NOP] * 12, load(5, ACC, STATUS)])     # nor later
        self.assertEqual((self.values[-1], self.bus.busy_cycles["accelerator"]), (6 | 2 << 8, 0))

    def test_the_uart_holds_the_next_byte_until_the_frame_is_out(self):
        # 16 cycles per bit: a byte accepted in cycle c lets the next one in at c + 161.
        edges = self.execute([store(8, IO, UART), load(5, IO, UART_STATUS), store(DATA, IO, UART), store(8, IO, UART)])
        self.assertEqual([b - a for a, b in zip(edges, edges[1:])], [9, 161 - 9, 161])
        self.assertEqual((self.values[1], self.bus.uart), (2, [1, 0, 1]))
        delay = [NOP] * 26                                          # the next request leaves 164 cycles after the first
        edges = self.execute([store(8, IO, UART), *delay, load(5, IO, UART_STATUS), store(8, IO, UART)])
        self.assertEqual((self.values[-2], edges[-1] - edges[-2]), (1, 8))
        self.assertEqual(TimedBus(PROFILE).uart_frame, 2171)        # the product: 217 cycles per bit

    def test_windows_and_cycles_per_function(self):
        two = addi(7, 0, 2)
        code = [store(8, IO, GPIO), NOP, load(5, DATA, 0), two, store(7, IO, GPIO), NOP, store(8, IO, GPIO), store(7, IO, GPIO)]
        spent = None

        def retire(cycle, commit):
            nonlocal spent
            spent = spent or Spent(bus)
            spent.retire(cycle, commit)
        bus = TimedBus(PROFILE)
        program = [lui(IO, BASES[IO]), lui(DATA, BASES[DATA]), addi(8, 0, 1), store(8, DATA, 0), *code, EBREAK]
        run(program, bus, retire=retire)
        self.assertEqual(windows(bus.marks), [6 + 10 + 6 + 8, 8])
        # Instruction 4 stores GPIO 1; `body` holds the instructions 5 to 7, `end` everything from the store of GPIO 2 on.
        self.assertEqual(spent.by_function({"end": 32, "start": 0, "body": 20}), {"body": 22, "end": 16})
        self.assertEqual(report(bus, "unknown")["gpio_1_to_2_cycles"], [30, 8])

    def test_windows_need_a_start(self):
        self.assertEqual(windows([(2, 5), (1, 10), (8, 11), (2, 17), (2, 20), (7, 21)]), [7])
        self.execute([store(8, IO, GPIO), store(8, IO, GPIO), addi(7, 0, 2), store(7, IO, GPIO)])
        self.assertEqual(windows(self.bus.marks), [8 + 6 + 8])                          # the same value again is no new start

    def test_cycles_are_counted_from_1_to_2_whatever_lies_between(self):
        bus = TimedBus(PROFILE)
        spent = Spent(bus)
        for value, cycle, counted in ((8, 10, 0), (2, 20, 0), (1, 30, 0), (8, 40, 10), (9, 50, 20), (2, 60, 30), (8, 70, 30)):
            bus.marks.append((value, cycle))
            spent.retire(cycle, (0,))
            self.assertEqual(sum(spent.cycles.values()), counted, value)

    def test_custom_instructions(self):
        for index, cycles in enumerate((8, 8, 8, 8, 9, 9, 8, 8, 9, 8, 9, 8)):           # as measured for O01
            word = index << 12 if index < 4 else 1 << 25 | index - 4 << 12
            self.assertEqual(fixed_cycles(word | 0x0B), cycles)

    def test_the_report_names_what_the_run_used(self):
        setup = [*job(DMA, a=0x10000000, dst=0x10010000, count=4), store(8, DMA, 0), *[NOP] * 9, load(5, DMA, STATUS)]
        self.execute(setup)
        self.assertEqual({key: value for key, value in report(self.bus, "x").items() if "cycles" in key}, {
            "cycles": self.bus.now, "gpio_1_to_2_cycles": [], "engine_busy_cycles": {"dma": 24, "accelerator": 0}, "cpu_port_wait_cycles": 0})
        for count in (0, 1, 2):
            self.execute([store(8, IO, UART)] * count)
            self.assertEqual(report(self.bus, "x").get("uart_frame_cycles"), 161 if count > 1 else None)

    def test_long_programs_keep_no_transactions(self):
        setup = job(ACC, a=0x10000000, b=0x10000020, dst=0x10000100, count=8)
        code = [*setup, store(8, ACC, 0), *[NOP] * 12, load(5, ACC, STATUS), load(5, DATA, 0x100)]
        self.execute(code)
        self.assertEqual((len(self.bus.accelerator_events), self.values[-1]), (17, 8 * 256))
        self.execute(code, trace_jobs=False)
        self.assertEqual((self.bus.accelerator_events, self.values[-1]), ([], 8 * 256))

    def test_an_endless_program_is_stopped(self):
        with self.assertRaisesRegex(ValueError, "instruction budget"):
            run([0x0000006F], TimedBus(PROFILE), max_steps=50)


class LabInputTests(unittest.TestCase):
    def test_one_bit_per_change_of_the_request_line(self):
        pins = LabInput(bytes([0b10110001, 0x01]))
        self.assertEqual(pins.read(1), 0)                   # no request yet
        got = []
        for index in range(18):
            value = pins.read(8 | (index + 1) % 2)
            self.assertEqual(pins.read(8 | (index + 1) % 2), value)     # the same request brings no new bit
            got.append(value)
        self.assertEqual([value & 1 for value in got[:16]], [1, 0, 0, 0, 1, 1, 0, 1, 1, 0, 0, 0, 0, 0, 0, 0])
        self.assertEqual([value >> 1 for value in got], [1, 0] * 8 + [0, 0])       # nothing left: no answer
        self.assertEqual(pins.bits, 16)


if __name__ == "__main__":
    unittest.main()
