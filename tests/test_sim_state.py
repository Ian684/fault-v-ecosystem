import unittest

from fv import load_profile
from run_sdk_smoke import ROOT, module_at


class StateTests(unittest.TestCase):
    def setUp(self):
        self.core = module_at("snapshot_cpu", ROOT/"packages/fault-sim/core.py")
        self.soc = module_at("snapshot_soc", ROOT/"packages/fault-sim/soc.py")
        self.profile, _ = load_profile("fv1-asic-core")

    def test_dma_snapshot_restores_ownership_and_prefix(self):
        firmware = ROOT/"evidence/k1-soc-20261203T101653Z-44a77565/firmware.bin"
        raw = firmware.read_bytes()
        words = [int.from_bytes(raw[i:i+4], "little") for i in range(0, len(raw), 4)]
        machine = self.core.Machine(words, self.soc.WordBus(self.profile))
        for _ in range(256):
            machine.step()
            if machine.bus.jobs["dma"]["status"] & 1:
                break
        else:
            self.fail("DMA did not become busy")
        state = machine.snapshot()
        with self.assertRaisesRegex(self.core.BusAccessError, "owns SRAM"):
            machine.bus.read(0x10010000)

        def suffix():
            trace = []
            for _ in range(256):
                event = machine.step()
                if machine.halt is not None:
                    return trace, machine.halt, machine.bus.output, machine.bus.events
                trace.append(event)
            self.fail("suffix did not halt")

        first = suffix()
        machine.restore(state)
        self.assertEqual(suffix(), first)
        with self.assertRaisesRegex(ValueError, "different image"):
            self.core.Machine([0x00100073]).restore(state)

    def test_dma_and_accelerator_conflict_and_reset(self):
        bus = self.soc.WordBus(self.profile)
        dma, acc = (self.profile["mmio"][engine+"_base"] for engine in ("dma","accelerator"))
        bus.write(0x10000000, 0x01020304)
        for base, registers in ((dma, {8:0x10000000,16:0x10010000,20:1,0:1}),
                                (acc, {8:0x10000000,12:0x10000000,16:0x10010004,20:1,0:1})):
            for offset, value in registers.items():
                bus.write(base+offset, value)
        self.assertEqual(bus.read(acc+4), 0x506)
        self.assertEqual(bus.read(acc+24), 0)
        with self.assertRaisesRegex(self.core.BusAccessError, "while busy"):
            bus.write(dma+20,2)
        bus.reset()
        self.assertEqual(bus.read(dma+4), 0)
        self.assertEqual(bus.read(acc+4), 0)
        self.assertFalse(bus.events)
        self.assertFalse(bus.accelerator_events)

    def test_run_budget(self):
        with self.assertRaisesRegex(ValueError, "instruction budget"):
            self.core.run([0x0000006f], max_steps=20)
