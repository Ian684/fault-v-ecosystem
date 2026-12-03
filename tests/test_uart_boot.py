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

    def test_fpga_rejects_loader(self):
        with self.assertRaisesRegex(ValueError,"UNSUPPORTED_TARGET"):
            self.boot.encode_packet(b"\0"*4,self.fpga)
