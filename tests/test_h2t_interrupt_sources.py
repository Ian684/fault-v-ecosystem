"""Directed rules from h2t_arch.md including §2 at 80e8693."""
import json
import unittest

from test_h2t_sim import BusAccessError, MIE, MIP, MSTATUS, ROOT, WordBus, h2t, nop, store


PENDING, ENABLE, CLAIM = 0x0C001000, 0x0C002000, 0x0C200004
CMD, ACK, FLAGS = 0x20001400, 0x20001410, 0x200018C0
RX, UART_STATUS, GPIO_CHANGE = 0x20000108, 0x20000104, 0x20000208


class SequencerFixture:
    def __init__(self):
        self.writes = []
        self.status = 0
        self.reject = False

    def write(self, addr, value, size):
        self.writes.append((addr, value, size))
        if self.reject or size != 4 or addr not in (CMD, 0x20001000):
            raise BusAccessError("fixture rejected the write")
        if addr == CMD and value == 0:  # EPOCH clears the inherited sticky error.
            self.status = 0

    def read(self, addr, size):
        if addr == FLAGS and size == 4:
            return 0  # H2 reserved status word.
        raise AssertionError(f"unexpected bus read {addr:#x}")


class InterruptSourcesTests(unittest.TestCase):
    def machine(self, bus=None, **options):
        return h2t.H2TMachine([nop()], bus, halt_on_trap=False, **options)

    def test_reset(self):
        # §6.2 lines 286–289: flags, PLIC state and RX valid reset to zero.
        m = self.machine()
        self.assertEqual(m.bus.read(FLAGS), 0)
        self.assertEqual(m.bus.read(GPIO_CHANGE), 0)
        self.assertIsNone(m.devices.uart_rx)
        for addr in (*range(0x0C000004, 0x0C000024, 4), PENDING, ENABLE, 0x0C200000, CLAIM):
            self.assertEqual(m.bus.read(addr), 0)
        self.assertEqual(m.plic.claimed, set())

    def test_flag_levels_and_w1c(self):
        # §6.2 lines 267, 274, 281–282 and §6.3 line 300.
        m = self.machine()
        m.devices.update_sequencer(done_pending=True, bus_err=True)
        self.assertEqual(m.bus.read(FLAGS), 3)
        self.assertEqual(m.bus.read(FLAGS), 3)  # Reading does not acknowledge either flag.
        self.assertEqual(m.bus.read(PENDING), 0x102)
        m.bus.write(ACK, 0xFFFFFFFC)  # Reserved bits and zero bits leave flags alone.
        self.assertEqual(m.bus.read(FLAGS), 3)
        m.bus.write(ACK, 1)
        self.assertEqual(m.bus.read(FLAGS), 2)
        self.assertEqual(m.bus.read(PENDING), 0x100)
        m.devices.update_sequencer(done_pending=True)
        m.bus.write(ACK, 2)
        self.assertEqual(m.bus.read(FLAGS), 1)
        self.assertEqual(m.bus.read(PENDING), 2)
        m.bus.write(ACK, 3)
        self.assertEqual(m.bus.read(FLAGS), 0)
        self.assertEqual(m.bus.read(PENDING), 0)

    def test_same_event_sequencer_set_wins(self):
        # §6.2 line 282: set wins over clear for each bit in the same event.
        m = self.machine()
        m.devices.update_sequencer(done_pending=True, bus_err=True, clear=3)
        self.assertEqual(m.bus.read(FLAGS), 3)

    def test_wrapper_completes_all_accepted_commands_even_without_busy(self):
        # §6.2 line 281: EPOCH, INPUT, RUN (including no work) and RELEASE all raise done.
        inner = SequencerFixture()
        m = self.machine(h2t.SequencerBus(inner, lambda: inner.status))
        for cmd in (0x000000, 0x100000, 0x200000, 0x300000):
            with self.subTest(command=cmd):
                m.bus.write(CMD, cmd)
                self.assertEqual(inner.writes[-1], (CMD, cmd, 4))
                self.assertEqual(m.bus.read(FLAGS), 1)
                m.bus.write(ACK, 1)

    def test_wrapper_waits_for_completion_and_distinguishes_errors(self):
        # §6.2 lines 268, 274, 281, 284: busy, failure and a rejected CPU access are distinct.
        inner = SequencerFixture()
        m = self.machine(h2t.SequencerBus(inner, lambda: inner.status))
        inner.status = 2
        m.bus.write(CMD, 0x200000)
        self.assertEqual(m.bus.read(FLAGS), 0)
        inner.status = 0
        m.devices.complete_command(inner.status)
        self.assertEqual(m.bus.read(FLAGS), 1)
        m.bus.write(ACK, 3)
        inner.status = 4
        m.bus.write(CMD, 0x200000)
        self.assertEqual(m.bus.read(FLAGS), 0)
        self.assertEqual(m.bus.read(PENDING), 4)
        m.devices.update_sequencer(done_pending=True, bus_err=True)
        m.devices.complete_command(inner.status)
        self.assertEqual(m.bus.read(FLAGS), 3)  # Failure leaves previously latched flags alone.
        m.bus.write(ACK, 3)
        self.assertEqual(m.bus.read(PENDING), 4)
        m.bus.write(CMD, 0)
        self.assertEqual(m.bus.read(PENDING), 2)
        m.bus.write(ACK, 3)
        inner.reject = True
        with self.assertRaises(BusAccessError):
            m.bus.write(CMD, 0x200000)
        self.assertEqual(m.bus.read(FLAGS), 0)

    def test_device_gateway_and_mei(self):
        # §6.2 lines 256–261 and §5 lines 186–190: claim masks a high level until complete.
        m = self.machine()
        m.bus.write(0x0C000004, 3)
        m.bus.write(ENABLE, 2)
        m.devices.done_pending = True
        m.csr_write(MIE, 0x800)
        m.csr_write(MSTATUS, 0x1808)
        self.assertEqual(m.step(), h2t.Trap(0x8000000B, 0, 0, 3))
        self.assertEqual(m.bus.read(CLAIM), 1)
        self.assertEqual(m.bus.read(PENDING), 0)
        self.assertEqual(m.csr_read(MIP), 0x80)
        m.bus.write(CLAIM, 1)
        self.assertEqual(m.bus.read(PENDING), 2)
        m.bus.write(ACK, 1)
        self.assertEqual(m.bus.read(CLAIM), 0)

    def test_uart_rx_valid_and_pop(self):
        # §6.2 line 272, §6.3 lines 304–305 and §8 lines 331–332.
        profile = json.loads((ROOT / "contracts/fv1-asic-core.json").read_bytes())
        m = self.machine(WordBus(profile))
        self.assertEqual(m.bus.read(UART_STATUS), 1)
        m.devices.uart_rx = 0
        self.assertEqual(m.bus.read(UART_STATUS), 5)
        self.assertEqual(m.bus.read(RX), 0)
        self.assertEqual(m.bus.read(PENDING), 0x60)
        m.devices.uart_rx = 0xA5
        self.assertEqual(m.bus.read(RX), 0xA5)
        self.assertEqual(m.bus.read(RX), 0xA5)
        m.bus.write(RX, 0)
        self.assertEqual(m.bus.read(UART_STATUS), 1)
        self.assertEqual(m.bus.read(PENDING), 0x20)

    def test_uart_rx_overrun(self):
        # Spec v0.3.2 (hardware 5e39a8f) §8: a byte arriving while the holding register is full is dropped, the held
        # byte is kept, and UART status bit 3 (overrun) is set; the pop clears it.
        profile = json.loads((ROOT / "contracts/fv1-asic-core.json").read_bytes())
        m = self.machine(WordBus(profile))
        m.devices.receive_uart(0x11)
        self.assertEqual(m.bus.read(UART_STATUS), 5)
        m.devices.receive_uart(0x22)
        self.assertEqual(m.bus.read(UART_STATUS), 13)
        self.assertEqual(m.bus.read(RX), 0x11)
        m.bus.write(RX, 0)
        self.assertEqual(m.bus.read(UART_STATUS), 1)
        self.assertEqual(m.bus.read(RX), 0)

    def test_uart_tx_level_follows_idle(self):
        # §6.2 lines 262 and 271: source 5 reflects the live TX idle state.
        profile = json.loads((ROOT / "contracts/fv1-asic-core.json").read_bytes())
        bus = WordBus(profile)
        m = self.machine(bus)
        self.assertEqual(m.bus.read(PENDING), 0x20)
        bus.uart_tx_idle = False
        self.assertEqual(m.bus.read(PENDING), 0)
        bus.uart_tx_idle = True
        self.assertEqual(m.bus.read(PENDING), 0x20)

    def test_gpio_change_flags_and_gateway(self):
        # §6.2 line 273 and §6.3 lines 298–299: sticky synchronized changes, per-pin W1C, set wins.
        m = self.machine()
        m.devices.sample_gpio(4)
        self.assertEqual(m.bus.read(GPIO_CHANGE), 0)
        m.devices.sample_gpio(7)
        self.assertEqual(m.bus.read(PENDING), 0x80)
        self.assertEqual(m.bus.read(GPIO_CHANGE), 3)
        self.assertEqual(m.bus.read(GPIO_CHANGE), 3)
        m.bus.write(GPIO_CHANGE, 1)
        self.assertEqual(m.bus.read(GPIO_CHANGE), 2)
        m.devices.sample_gpio(3)
        self.assertEqual(m.bus.read(GPIO_CHANGE), 2)  # Unchanged synchronized pins do not reassert.
        m.devices.sample_gpio(1, clear=2)
        self.assertEqual(m.bus.read(GPIO_CHANGE), 2)  # Falling edge wins over the simultaneous clear.
        m.bus.write(GPIO_CHANGE, 2)
        self.assertEqual(m.bus.read(PENDING), 0)

    def test_hook_drives_stream_levels_and_unknown_backends(self):
        # §6.2 lines 259–271 and 288–289: the hook supplies live levels where the bus lacks state.
        high = {2, 3}
        m = self.machine(source_level=high.__contains__)
        self.assertEqual(m.bus.read(PENDING), 0x0C)
        high.clear()
        high.update((4, 5))
        self.assertEqual(m.bus.read(PENDING), 0x30)
        high.clear()
        self.assertEqual(m.bus.read(PENDING), 0)

    def test_trap_mode_rejects_wrong_width_or_direction(self):
        # §2 lines 50–52 and §6.2 lines 281–282: check before dispatch.
        m = self.machine()
        m.devices.done_pending = True
        for addr in (ACK, FLAGS, GPIO_CHANGE, RX):
            with self.subTest(addr=hex(addr)):
                with self.assertRaises(BusAccessError):
                    m.bus.write(addr, 3, 1)
        with self.assertRaises(BusAccessError):
            m.bus.read(ACK)
        with self.assertRaises(BusAccessError):
            m.bus.write(FLAGS, 3)
        self.assertEqual(m.bus.read(FLAGS), 1)

    def test_config_and_cert_store_access_faults(self):
        for halt in (False, True):
            for addr, status in ((0x20001000, 2), (0x20001408, 0), (0x2000140C, 0)):
                with self.subTest(halt=halt, addr=hex(addr)):
                    inner = SequencerFixture()
                    inner.status = status
                    bus = h2t.SequencerBus(inner, lambda: inner.status)
                    m = h2t.H2TMachine([store(2, 1, 2, 0)], bus, halt_on_trap=halt)
                    m.registers[1:3] = [addr, 42]
                    event = m.step()
                    if halt:
                        self.assertEqual(m.halt, (7, 0, addr))
                    else:
                        self.assertEqual(event, h2t.Trap(7, 0, addr, 3))
                    self.assertEqual(inner.writes, [])
                    inner.status = 0
                    m.bus.write(0x20001000, 42)
                    self.assertEqual(inner.writes, [(0x20001000, 42, 4)])

    def test_h2t_mmio_in_both_modes(self):
        for halt in (False, True):
            inner = SequencerFixture()
            m = h2t.H2TMachine([nop()], h2t.SequencerBus(inner, lambda: inner.status), halt_on_trap=halt)
            m.bus.write(CMD, 0x300000)
            self.assertEqual(m.bus.read(FLAGS), 1)
            m.bus.write(ACK, 1)
            self.assertEqual(m.bus.read(FLAGS), 0)
            m.devices.receive_uart(65)
            m.devices.sample_gpio(3)
            self.assertEqual(m.bus.read(0x20000108), 65)
            self.assertEqual(m.bus.read(0x20000208), 3)
            self.assertEqual(inner.writes, [(CMD, 0x300000, 4)])
            self.assertEqual(m.bus.read(FLAGS), 0)
