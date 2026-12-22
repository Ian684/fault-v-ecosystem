"""The memories and device registers that FaultSim gives a program: plain RAM, the 1.0 bus with its two engines, the 2.0 bus."""
import json
import sys
import unittest

from fv import ROOT, load_profile

sys.path.insert(0, str(ROOT / "packages/fault-sim"))
import soc  # noqa: E402
import soc_v2  # noqa: E402
from bus import BusAccessError, Ram  # noqa: E402

DMEM, SCRATCH = 0x10000000, 0x10010000
BUSY, DONE = 1, 2


class RamTests(unittest.TestCase):
    def test_bytes_and_halfwords_are_little_endian(self):
        ram = Ram([(0, 8)])
        ram.write(0, 0x11223344)
        ram.write(1, 0xAAFF, 1)
        ram.write(6, 0xBEEF, 2)
        self.assertEqual((ram.read(0), ram.read(1, 1), ram.read(2, 2), ram.read(6, 2)), (0x1122FF44, 0xFF, 0x1122, 0xBEEF))

    def test_only_written_bytes_can_be_read(self):
        ram = Ram([(0, 8)])
        ram.write(4, 0x55, 1)
        self.assertEqual(ram.read(4, 1), 0x55)
        for address, size in ((0, 4), (5, 1), (4, 2), (4, 4)):
            with self.subTest(address=address, size=size), self.assertRaisesRegex(ValueError, "uninitialized SRAM"):
                ram.read(address, size)
        ram.write(5, 0x66, 1)
        self.assertEqual(ram.read(4, 2), 0x6655)
        ram.write(6, 0x8877, 2)
        self.assertEqual((ram.read(4), ram.partial_masks), (0x88776655, {}))
        ram.write(4, 0, 1)                                  # a word that was complete stays complete
        self.assertEqual(ram.read(4), 0x88776600)

    def test_a_word_loaded_from_an_image_is_complete(self):
        ram = Ram([(0, 8)])
        ram.words[0] = 0x01020304
        ram.write(0, 0xFF, 1)
        self.assertEqual(ram.read(0), 0x010203FF)

    def test_misaligned_wide_and_outside_accesses_fault(self):
        ram = Ram([(0, 8), (16, 20)])
        for address, size in ((1, 4), (2, 4), (1, 2), (0, 8), (0, 3), (8, 4), (12, 4), (20, 1)):
            with self.subTest(address=address, size=size), self.assertRaises(BusAccessError):
                ram.write(address, 0, size)
        ram.write(16, 7)
        self.assertEqual(ram.read(16), 7)


class WordBusTests(unittest.TestCase):
    def setUp(self):
        self.profile, _ = load_profile("fv1-asic-core")
        self.bus = soc.WordBus(self.profile)
        self.mmio = self.profile["mmio"]
        for index, word in enumerate((0x01020304, 0x05060708, 0xFFFFFFFF, 0x7F7F7F7F)):
            self.bus.write(DMEM + 4 * index, word)

    def register(self, engine, name):
        return self.mmio[engine + "_base"] + self.mmio["job_offsets"][name]

    def start(self, engine, **registers):
        for name, value in registers.items():
            self.bus.write(self.register(engine, name), value)
        self.bus.write(self.register(engine, "control"), 1)

    def status(self, engine):
        return self.bus.read(self.register(engine, "status"))

    def test_dma_copies_words_in_order(self):
        self.start("dma", src_a=DMEM, dst=SCRATCH, count=2)
        self.assertEqual(self.bus.read(self.register("dma", "progress")), 0)            # only the status read completes a job
        with self.assertRaisesRegex(BusAccessError, "dma owns"):
            self.bus.read(SCRATCH + 4)
        with self.assertRaisesRegex(BusAccessError, "dma owns"):
            self.bus.write(DMEM + 4, 0, 1)
        self.assertEqual(self.bus.read(DMEM + 8), 0xFFFFFFFF)                           # not part of the job
        self.assertEqual(self.status("dma"), DONE)
        self.assertEqual(self.bus.events, [("read", DMEM, 0x01020304), ("write", SCRATCH, 0x01020304),
                                           ("read", DMEM + 4, 0x05060708), ("write", SCRATCH + 4, 0x05060708)])
        self.assertEqual((self.bus.read(SCRATCH + 4), self.bus.read(self.register("dma", "progress"))), (0x05060708, 2))
        self.assertEqual(self.bus.accelerator_events, [])

    def test_accelerator_sums_signed_products(self):
        self.start("accelerator", src_a=DMEM, src_b=DMEM + 8, dst=SCRATCH, count=2)
        self.assertEqual(self.status("accelerator"), DONE)
        total = -(1 + 2 + 3 + 4) + 127 * (5 + 6 + 7 + 8)
        self.assertEqual(self.bus.read(SCRATCH), total)
        self.assertEqual([event[0] for event in self.bus.accelerator_events], ["read"] * 4 + ["write"])
        self.assertEqual(self.bus.events, [])

    def test_every_operand_of_the_accelerator_is_checked(self):
        for change, cause in ((dict(src_b=DMEM + 2), 2), (dict(src_b=0x20000000), 3), (dict(dst=DMEM + 8), 4), (dict(count=1025), 1)):
            with self.subTest(change=change):
                self.start("accelerator", **dict(src_a=DMEM, src_b=DMEM + 8, dst=SCRATCH, count=2) | change)
                self.assertEqual(self.status("accelerator"), 6 | cause << 8)

    def test_engines_conflict_only_while_the_other_one_runs_on_the_same_memory(self):
        job = dict(src_a=DMEM, src_b=DMEM, dst=SCRATCH, count=1)
        self.start("accelerator", **job)
        self.start("dma", src_a=DMEM + 4, dst=SCRATCH, count=1)                         # writes the word of the running job
        self.assertEqual(self.status("dma"), 6 | 5 << 8)
        self.start("dma", src_a=DMEM + 4, dst=SCRATCH + 8, count=1)                     # other memory
        self.assertEqual(self.status("dma"), DONE)
        self.assertEqual(self.status("accelerator"), DONE)
        self.start("dma", src_a=DMEM + 4, dst=SCRATCH, count=1)                         # the other engine is done
        self.start("accelerator", **job)                                                # and now the other way round
        self.assertEqual(self.status("accelerator"), 6 | 5 << 8)
        self.assertEqual(self.status("dma"), DONE)
        self.assertEqual(self.bus.read(SCRATCH), 0x05060708)

    def test_control_register(self):
        control = self.register("dma", "control")
        self.start("dma", src_a=DMEM, dst=DMEM, count=1)
        self.assertEqual(self.status("dma"), 6 | 4 << 8)
        self.bus.write(control, 0)                                                      # no effect
        self.assertEqual(self.status("dma"), 6 | 4 << 8)
        self.bus.write(control, 2)
        self.assertEqual(self.status("dma"), 0)
        with self.assertRaisesRegex(BusAccessError, "unsupported dma control"):
            self.bus.write(control, 3)
        for name in ("status", "progress", "fault_addr"):
            with self.subTest(name=name), self.assertRaisesRegex(BusAccessError, "read-only"):
                self.bus.write(self.register("dma", name), 1)

    def test_device_registers(self):
        for name, mask in (("program_status", 0xFFFFFFFF), ("gpio_out", 15), ("uart_data", 255)):
            self.bus.write(self.mmio[name], 0xABCDEF97)
            self.assertEqual(self.bus.output[name], 0xABCDEF97 & mask)
        self.assertEqual([self.bus.read(self.mmio[name]) for name in ("program_status", "gpio_out", "gpio_in", "uart_status")],
                         [0xABCDEF97, 7, 0, 1])
        for address, size in ((self.mmio["gpio_out"], 1), (self.mmio["gpio_out"], 2), (self.mmio["gpio_out"] + 2, 4), (0x20000800, 4), (0, 4)):
            for access in (lambda: self.bus.read(address, size), lambda: self.bus.write(address, 0, size)):
                with self.subTest(address=address, size=size), self.assertRaisesRegex(BusAccessError, "unsupported MMIO"):
                    access()

    def test_uart(self):
        for value in (0x141, 0x42):
            self.bus.write(self.mmio["uart_data"], value)
        self.bus.write(self.mmio["gpio_out"], 7)
        self.assertEqual(self.bus.uart, [0x41, 0x42])
        self.bus.uart_tx_idle = False
        self.assertEqual(self.bus.read(self.mmio["uart_status"]), 2)

    def test_lab_input_gives_one_bit_per_flip_of_the_request(self):
        out, pins = self.mmio["gpio_out"], self.mmio["gpio_in"]

        def ask(value):
            self.bus.write(out, value)
            return self.bus.read(pins)
        self.assertEqual(ask(9), 0)                                                     # nothing on the pins
        self.bus.gpio_input = soc.LabInput(bytes((0b10001101, 0b1)))
        self.assertEqual([ask(8), ask(1), ask(11), ask(0)], [0] * 4)                    # no request, or not a flip
        got = [ask(9 - i % 2) for i in range(16)]                                       # acknowledge in bit 1, data in bit 0
        self.assertEqual([value & 1 for value in got], [1, 0, 1, 1, 0, 0, 0, 1, 1] + [0] * 7)
        self.assertEqual([value >> 1 for value in got], [1, 0] * 8)
        self.assertEqual([ask(9), ask(8)], [0, 0])                                      # all bits are out: no answer
        self.bus.gpio_input = soc.LabInput(b"\x01")
        self.assertEqual([ask(9), ask(9), ask(1), ask(8)], [3, 3, 3, 0])                 # the pins hold their value

    def test_stack_writes_are_the_top_kilobyte_of_dmem(self):
        for address in (0x10003BFC, 0x10003C00, 0x10003FFC, SCRATCH):
            self.bus.write(address, 1)
        self.assertEqual(self.bus.stack_writes, [(0x10003C00, 1), (0x10003FFC, 1)])

    def test_the_trace_of_jobs_has_a_limit(self):
        for index in range(1024):
            self.bus.write(DMEM + 4 * index, index)
        for _ in range(8):
            self.start("dma", src_a=DMEM, dst=DMEM + 4096, count=1024)
            self.assertEqual(self.status("dma"), DONE)
        self.start("dma", src_a=DMEM, dst=DMEM + 4096, count=1)
        with self.assertRaisesRegex(ValueError, "budget"):
            self.status("dma")

    def test_without_a_trace_there_is_no_limit(self):
        self.bus = soc.WordBus(self.profile, trace_jobs=False)
        for index in range(1024):
            self.bus.write(DMEM + 4 * index, index)
        for _ in range(9):
            self.start("dma", src_a=DMEM, dst=DMEM + 4096, count=1024)
            self.assertEqual(self.status("dma"), DONE)
        self.start("accelerator", src_a=DMEM, src_b=DMEM + 4096, dst=SCRATCH, count=3)
        self.assertEqual((self.status("accelerator"), self.bus.read(SCRATCH)), (DONE, 5))
        self.assertEqual((self.bus.events, self.bus.accelerator_events), ([], []))


class BootTests(unittest.TestCase):
    def test_the_boot_loader_clears_the_rest_of_the_memory(self):
        image = bytes((1, 0, 0, 0, 2, 0, 0, 0x80))
        for profile, zeros in (({}, 0), ({"boot_protocol": {"zero_fill_unused_imem": False, "max_words": 4}}, 0),
                               ({"boot_protocol": {"zero_fill_unused_imem": True, "max_words": 4}}, 2)):
            self.assertEqual(soc.boot_words(image, profile), [1, 0x80000002] + [0] * zeros)


class V2BusTests(unittest.TestCase):
    def setUp(self):
        self.bus = soc_v2.V2Bus(json.loads((ROOT / "contracts/fv2-pynq-k4_75.target.json").read_text(encoding="utf-8")), [5, -1])
        self.status, self.stream = (self.bus.map[name][0] for name in ("program_status", "stream_io"))

    def test_streams_and_status(self):
        self.assertEqual([self.bus.read(self.stream + offset) for offset in (4, 0, 4, 0, 4)], [2, 5, 1, 0xFFFFFFFF, 0])
        with self.assertRaisesRegex(soc_v2.InputExhausted, "after 2 words"):
            self.bus.read(self.stream)
        self.bus.write(self.stream + 8, -2)
        self.bus.write(self.status, 1 << 32 | 9)
        self.assertEqual((self.bus.output, self.bus.program_status, self.bus.read(self.status)), ([0xFFFFFFFE], 9, 9))
        self.bus.inputs = [0] * 1000
        self.assertEqual(self.bus.read(self.stream + 4), 512)                           # the depth of the FIFO

    def test_undeclared_accesses_fault(self):
        sequencer = self.bus.map["sequencer_mmio"][0]
        for address, size in ((self.status, 1), (self.stream, 2), (self.stream + 4, 1), (self.stream + 8, 4), (self.stream + 12, 4), (sequencer, 4), (0, 4)):
            with self.subTest(read=address, size=size), self.assertRaisesRegex(BusAccessError, "2.0 read"):
                self.bus.read(address, size)
        for address, size in ((self.status, 2), (self.stream, 4), (self.stream + 4, 4), (self.stream + 8, 1), (self.stream + 12, 4), (sequencer, 4), (0, 4)):
            with self.subTest(write=address, size=size), self.assertRaisesRegex(BusAccessError, "2.0 write"):
                self.bus.write(address, 0, size)
        self.assertEqual((self.bus.consumed, self.bus.output), (0, []))

    def test_both_memories_load(self):
        self.bus.load(SCRATCH + 4096 - 8, [1, 2])
        self.bus.load(DMEM, [3])
        self.assertEqual((self.bus.read(SCRATCH + 4092), self.bus.read(DMEM, 2)), (2, 3))
        self.bus.write(DMEM + 2, 0x1234, 2)
        self.assertEqual(self.bus.read(DMEM), 0x12340003)
        with self.assertRaises(BusAccessError):
            self.bus.load(SCRATCH + 4096, [1])
