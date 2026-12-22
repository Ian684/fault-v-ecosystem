import unittest

from fv import load_profile
from isa_cases import EBREAK, imm, store
from run_sdk_smoke import ROOT, module_at


class CycleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.core = module_at("cycle_core", ROOT / "packages/fault-sim/core.py")
        cls.timing = module_at("cycle_model", ROOT / "packages/fault-sim/v1_cycles.py")
        cls.profile, _ = load_profile("fv1-asic-core")

    def test_retirement_costs(self):
        def cost(word):
            return next(self.timing.timeline([(0, word, 0, 0, False)], self.profile["mmio"]))[0]

        for word, expected in [(0x13, 6), (0x63, 6), (0x1063, 6), (0x6f, 6), (0x67, 6),
                               (0xf, 5), (0x2003, 10), (0x2023, 9)]:
            self.assertEqual(cost(word), expected)
        for index, expected in enumerate([8, 8, 8, 8, 9, 9, 8, 8, 9, 8, 9, 8]):
            encoding = index << 12 if index < 4 else (1 << 25) | ((index - 4) << 12)
            self.assertEqual(cost(encoding | 0xb), expected)

    def test_status_is_dmem_and_gpio_is_io(self):
        bus = module_at("cycle_bus", ROOT / "packages/fault-sim/soc.py").WordBus(self.profile)
        # lui x1,0x20000; sw x0,0(x1); addi x2,x0,1; sw x2,512(x1);
        # repeat unchanged GPIO; addi x2,x2,1; sw x2,512(x1); ebreak
        words = [0x200000b7, 0xa023, 0x100113, 0x2020a023,
                 0x2020a023, 0x110113, 0x2020a023, 0x100073]
        commits, halt = self.core.run(words, bus)
        self.assertEqual(halt[0], 9)
        result = self.timing.predict(commits, bus.mmio, "unknown")
        self.assertEqual(result["model"], "estimated")
        self.assertEqual(result["cycles"], 51)
        self.assertEqual(result["gpio_1_to_2_cycles"], [22])

    def windows(self, *body):
        """Cycles and windows of a program with x1 = the base of the device registers."""
        bus = module_at("cycle_bus", ROOT / "packages/fault-sim/soc.py").WordBus(self.profile)
        commits, halt = self.core.run([0x200000b7, *body, EBREAK], bus)
        self.assertEqual(halt[0], 9)
        result = self.timing.predict(commits, bus.mmio, "unknown")
        return result["cycles"], result["gpio_1_to_2_cycles"]

    def test_gpio_windows(self):
        gpio = self.profile["mmio"]["gpio_out"] - 0x20000000
        one, two, load = [imm(0x13, 2, 0, 0, 1), store(2, 1, 2, gpio)], [imm(0x13, 2, 0, 0, 2), store(2, 1, 2, gpio)], imm(3, 3, 2, 1, gpio)
        self.assertEqual(self.windows(load), (6 + 9, []))
        self.assertEqual(self.windows(*one, *two), (6 + 14 * 2, [14]))
        self.assertEqual(self.windows(*one, load, *one, *two), (6 + 14 + 9 + 14 * 2, [9 + 14 * 2]))     # the same value starts nothing
        self.assertEqual(self.windows(*two, *one, *two, *one), (6 + 14 * 4, [14]))                      # a 2 without a 1 ends nothing

    def test_one_byte_on_the_uart(self):
        uart = self.profile["mmio"]["uart_data"] - 0x20000000
        self.assertEqual(self.windows(store(2, 1, 0, uart)), (6 + 8, []))
        base = (0, 0x200000b7, 1, 0x20000000, True)
        write, read = (4, store(2, 1, 0, uart), 0, 0, False), (4, imm(3, 3, 2, 1, uart), 3, 0, True)
        for commits in ([base, write, write], [base, read]):                    # a second byte may have to wait
            with self.assertRaisesRegex(ValueError, "UART"):
                self.timing.predict(commits, self.profile["mmio"], "unknown")

    def test_a_row_without_a_register_write_changes_no_register(self):
        gpio = store(2, 1, 0, self.profile["mmio"]["gpio_out"] - 0x20000000)
        rows = [(0, 0x200000b7, 1, 0x20000000, True), (4, 0x63, 1, 5, False), (8, gpio, 0, 0, False)]
        self.assertEqual([cycle for cycle, _ in self.timing.timeline(rows, self.profile["mmio"])], [6, 12, 20])

    def test_excluded_jobs_and_illegal_m(self):
        commits = [(0, 0x200000b7, 1, 0x20000000, True), (4, 0x3000a023, 0, 0, False)]
        with self.assertRaisesRegex(ValueError, "excludes jobs"):
            self.timing.predict(commits, self.profile["mmio"], "unknown")
        for word in (0x02000033, 0x02004033):
            self.assertEqual(self.core.run([word]), ([], (1, 0, 0)))


class ScopeTests(unittest.TestCase):
    """ADR 0034: the accurate scope is the 5 derivation packages plus the 16 held-out packages, bound to the receipt."""

    @classmethod
    def setUpClass(cls):
        cls.timing = module_at("cycle_scope", ROOT / "packages/fault-sim/v1_cycles.py")

    def test_validated_set_is_exactly_the_passing_holdout(self):
        import hashlib
        import json
        raw = (ROOT / "evidence/o01-holdout-20261213-01/receipt.json").read_bytes()
        self.assertEqual(hashlib.sha256(raw).hexdigest(), self.timing.HOLDOUT_RECEIPT_SHA256)
        receipt = json.loads(raw)
        self.assertEqual(receipt["exit"], 0)
        passing = {p["package_sha256"] for p in receipt["programs"]
                   if all(b["mismatched_edges"] == 0 for b in p["boots"])}
        self.assertEqual(set(self.timing.VALIDATED), passing)
        self.assertEqual(len(self.timing.VALIDATED), 16)
        self.assertFalse(self.timing.VALIDATED & self.timing.FROZEN)

    def test_labels(self):
        held = next(iter(self.timing.VALIDATED))
        frozen = next(iter(self.timing.FROZEN))
        self.assertEqual(self.timing.predict([], {}, held)["model"], "accurate")
        self.assertEqual(self.timing.predict([], {}, held)["basis"], "held-out")
        self.assertEqual(self.timing.predict([], {}, frozen)["basis"], "derived")
        # Control: a package outside both sets (one hex digit changed) stays estimated.
        other = ("0" if held[0] != "0" else "1") + held[1:]
        self.assertEqual(self.timing.predict([], {}, other)["model"], "estimated")
        self.assertIsNone(self.timing.predict([], {}, other)["basis"])
