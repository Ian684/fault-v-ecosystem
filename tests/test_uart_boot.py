import unittest

from run_sdk_smoke import ROOT, module_at
from fv import load_profile


class BootPacketTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.boot = module_at("uart_boot", ROOT/"packages/fault-sdk/uart_boot.py")
        cls.asic, _ = load_profile("fv1-asic-core")
        cls.fpga, _ = load_profile("fv1-fpga-demo")

    def test_known_crc_and_little_endian(self):
        packet = self.boot.encode_packet(b"\0\0\0\0",self.asic)
        self.assertEqual(packet.hex(),"465601000100000000001cdf4421")

    def test_reject_impossible_payload(self):
        for candidate in (b"",b"abc",b"\0"*16388):
            with self.subTest(length=len(candidate)), self.assertRaises(ValueError):
                self.boot.encode_packet(candidate,self.asic)

    def test_incomplete_words_and_sizes(self):
        for candidate in (b"\0" * 5, bytearray(4), "\0" * 4, None):
            with self.subTest(candidate), self.assertRaisesRegex(ValueError, "complete 32-bit words"):
                self.boot.encode_packet(candidate, self.asic)
        for words in (0, 4097):
            with self.subTest(words), self.assertRaisesRegex(ValueError, "word count"):
                self.boot.encode_packet(bytes(4 * words), self.asic)
        self.assertEqual(self.boot.encode_packet(bytes(4 * 4096), self.asic)[4:6], b"\x00\x10")

    def test_another_format_rejects(self):
        for change in ({"sync_hex": "46 56 02 00"}, {"length_encoding": "u16_be"}):
            with self.subTest(change), self.assertRaisesRegex(ValueError, "ABI_MISMATCH"):
                self.boot.encode_packet(bytes(4), {**self.asic, "boot_protocol": {**self.asic["boot_protocol"], **change}})

    def test_fpga_rejects_loader(self):
        with self.assertRaisesRegex(ValueError,"UNSUPPORTED_TARGET"):
            self.boot.encode_packet(b"\0"*4,self.fpga)
