import json
import unittest

import run_o02 as sim


class ParserTests(unittest.TestCase):
    row = "0 00000000 00000297 3 5 00000000 00000000 0 0 0 0 0 0 0 0 0 0 1 -"
    event = "EVENT 0 10 a 0 a"

    def test_radices(self):
        self.assertEqual(list(sim.parse(self.row, self.event))[0][0], 10)

    def test_bad_event(self):
        for log in ("", "EVENT 0", "EVENT 1 10 a 0 a", "EVENT 0 10 a 0 b"):
            with self.subTest(log=log), self.assertRaises(ValueError):
                list(sim.parse(self.row, log))

    def test_short_record(self):
        with self.assertRaisesRegex(ValueError, "trace shape"):
            list(sim.parse(self.row[:-2], self.event))

    def test_small_reference(self):
        self.assertEqual(sim.reference(3), [6, 14, ((3*33 ^ 2)*33 ^ 1)])


class ReplayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.out = sim.ROOT / "evidence" / "o02-h2t1-20261218T035232Z-a84266ff"
        if not cls.out.exists():
            raise unittest.SkipTest("O02 raw evidence absent in sparse checkout")
        cls.trace, cls.log, cls.disasm = sim.inputs(cls.out, "normal")

    def test_receipt_and_controls(self):
        receipt = json.loads((self.out / "receipt.json").read_text())
        self.assertEqual(receipt["exit"], 0)
        self.assertEqual(receipt["upstream_commit"], sim.PIN)
        self.assertEqual(receipt["sha256"], {p.name: sim.sha(p.read_bytes())
                         for p in self.out.iterdir() if p.name != "receipt.json"})
        self.assertEqual(sim.audit(self.out), receipt["checks"])

    def mutate(self, match, column, value, reason):
        rows = self.trace.splitlines()
        i = next(i for i, row in enumerate(rows) if match in row)
        fields = rows[i].split()
        self.assertNotEqual(fields[column], value)
        fields[column] = value
        rows[i] = " ".join(fields)
        with self.assertRaisesRegex(ValueError, reason):
            sim.check("\n".join(rows), self.log, self.disasm)

    def test_wrong_irq(self):
        self.mutate(" 1 80000007 0 ", 16, "80000003", "MTIP entry")

    def test_wrong_resume(self):
        rows = self.trace.splitlines()
        returns = [i for i, line in enumerate(rows) if " 30200073 " in line]
        i = returns[3] + 1
        fields = rows[i].split()
        fields[1] = f"{int(fields[1], 16) + 4:08x}"
        rows[i] = " ".join(fields)
        with self.assertRaisesRegex(ValueError, "entry/resume PC"):
            sim.check("\n".join(rows), self.log, self.disasm)

    def test_early_interrupt(self):
        # Move the entire timeline back three clocks, preserving all intervals.
        lines = self.log.splitlines()
        for i, line in enumerate(lines):
            if line.startswith("EVENT "):
                fields = line.split()
                time = int(fields[2]) - 3
                fields[2] = str(time)
                fields[3] = fields[5] = format(time, "x")
                lines[i] = " ".join(fields)
        with self.assertRaisesRegex(ValueError, "IRQ deadline"):
            sim.check(self.trace, "\n".join(lines), self.disasm)

    def test_bad_frame(self):
        self.mutate(" 10000004 0 f ", 10, "ffffffff", "saved frame")

    def test_bad_result(self):
        self.mutate(" 10000184 0 f ", 10, "ffffffff", "results")

    def test_missing_halt(self):
        with self.assertRaisesRegex(ValueError, "termination"):
            sim.check(self.trace, self.log.replace("HALT ", "STOP "), self.disasm)
