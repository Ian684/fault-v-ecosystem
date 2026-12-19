import importlib.util
import unittest
from lab04_checks import check, compare, ports, recompute, reject


class TraceTests(unittest.TestCase):
    def setUp(self):
        self.refs = [{"cls": 1, "logits": [-1, 4]}]
        self.events = ports("""PORT 20 225 f3000000
PORT 40 425 f2000000
PORT 45 475 ffffffff
PORT 48 505 00000004
PORT 50 525 00000001
PORT 56 585 f4000000
PORT 59 615 00000001""")

    def test_class_endpoint_excludes_f4(self):
        self.assertEqual(check(self.events, self.refs), [30])

    def test_mutations(self):
        for index, row in [(0, (20, 225, 0xf3000001)), (4, (51, 525, 1)),
                           (4, (50, 525, 0)), (2, (45, 475, 0))]:
            with self.subTest(row=row), self.assertRaises(ValueError):
                check(self.events[:index] + [row] + self.events[index+1:], self.refs)
        with self.assertRaises(ValueError):
            check(self.events[:-1], self.refs)
        with self.assertRaises(ValueError):
            ports("PORT 0 0 xxxxxxxx")

    @unittest.skipUnless(importlib.util.find_spec("numpy"), "numpy is not installed in this interpreter; the Linux host suite runs it")
    def test_statistics(self):
        self.assertEqual(recompute([1., 3.]), (2., [1., 3.]))
        item = dict(limited=True, n_ok=2, n_units=2, failed_or_missing=[],
                    metric="l2", median=2., ci95=[1., 3.])
        compare(item, 2., [1., 3.], 2)
        for edit in (dict(limited=False), dict(n_ok=1), dict(median=1.), dict(ci95=[1., 2.])):
            with self.assertRaises(ValueError):
                compare(item | edit, 2., [1., 3.], 2)
        with self.assertRaises(ValueError):
            reject(compare, item, 2., [1., 3.], 2)
