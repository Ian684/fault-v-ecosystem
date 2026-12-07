import unittest

from run_rtl import GOLDEN, HALT, PROGRAM, ROOT, load_profile
from run_scenario_b_gpio import verify_stack
from run_sdk_smoke import module_at
from run_soc_dma import compare, normalize_verilator_boots


class SocCompareTests(unittest.TestCase):
    def test_stack_partition_checks_both_boots_and_static_storage(self):
        profile, _ = load_profile("fv1-asic-core")
        top = 0x10004000
        ranges = [[top - 256, top]] * 2
        manifest = {"segments": [{"name": ".bss", "address": top - 2048, "size": 1024}]}
        self.assertEqual(verify_stack(profile, manifest, ranges)["observed_stack_peak"], 256)
        for bad in ([[top - 1040, top]] * 2, [[top - 257, top]] * 2, [ranges[0], [top - 272, top]]):
            with self.subTest(ranges=bad), self.assertRaises(ValueError):
                verify_stack(profile, manifest, bad)
        manifest["segments"][0]["size"] += 1
        with self.assertRaises(ValueError):
            verify_stack(profile, manifest, ranges)

    def test_original_cpu_golden(self):
        sim = module_at("original_cpu", ROOT / "packages/fault-sim/core.py")
        self.assertEqual(sim.run(PROGRAM), (GOLDEN, HALT))

    def test_word_bus_reset_and_invalid_dma(self):
        model = module_at("word_bus", ROOT / "packages/fault-sim/soc.py")
        profile, _ = load_profile("fv1-asic-core")
        bus = model.WordBus(profile)
        base = profile["mmio"]["dma_base"]
        src = 0x10000000
        bus.write(src, 0x12345678)
        for a, b, count, flags in [(src, src, 0, 0x106), (src+1, src, 1, 0x206),
                                   (src, 0x20000000, 1, 0x306), (src, src, 1, 0x406)]:
            with self.subTest(flags=flags):
                bus.write(base + 8, a)
                bus.write(base + 16, b)
                bus.write(base + 20, count)
                bus.write(base, 1)
                self.assertEqual(bus.read(base + 4), flags)
                self.assertEqual(bus.read(base + 24), 0)
                self.assertEqual(bus.events, [])
        bus.reset()
        self.assertEqual(bus.read(base + 4), 0)
        self.assertEqual(bus.read(src), 0x12345678)

    def test_comparison_rejects_wrong_or_extra_observations(self):
        modeled = [{"halt": (9, 0x38, 0), "output": {"program_status": 1, "gpio_out": 5, "uart_data": 68},
                    "dma": [["read", 0x10000000], ["write", 0x10010000, 0x01020304]],
                    "stack_writes": [(0x10003ffc, 3)]}]
        raw = """FV_BAD_CRC
FV_DMA_READ 0 10000000
FV_DMA_WRITE 0 10010000 01020304
FV_STACK 0 10003ffc 00000003
FV_UART 0 44
FV_FINAL 0 00001205 00000038 00000000 5 133
FV_SOC_DONE"""
        self.assertEqual(compare(raw, modeled)[0]["retirements"], 133)
        for old, new in [("01020304", "01020305"), ("FV_UART 0 44", "FV_UART 0 45"),
                         ("FV_BAD_CRC\n", ""), ("FV_SOC_DONE", "FV_UART 9 44\nFV_SOC_DONE")]:
            with self.subTest(old=old), self.assertRaises(ValueError):
                compare(raw.replace(old, new), modeled)

    def test_verilator_first_boot_labels_use_only_explicit_delimiters(self):
        raw = "FV_BAD_CRC\nFV_TIMING -1 1 20\nFV_UART -1 4e\nFV_FINAL 0 x\nFV_UART 1 4e\nFV_FINAL 1 y\nFV_SOC_DONE"
        corrected = normalize_verilator_boots(raw)
        self.assertIn("FV_TIMING 0 1 20", corrected)
        self.assertIn("FV_UART 0 4e\nFV_FINAL 0 x\nFV_UART 1 4e", corrected)
        for broken in (raw.replace("FV_BAD_CRC\n", ""), raw.replace("FV_FINAL 0", "FV_FINAL 1"),
                       raw.replace("FV_UART 1", "FV_UART -1")):
            with self.assertRaisesRegex(ValueError, "RTL"):
                normalize_verilator_boots(broken)
