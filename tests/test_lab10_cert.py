"""Small hand-calculated fixtures for the LAB10 integer reference and trace reader."""
import unittest

try:
    import numpy as np
except ModuleNotFoundError:  # The minimal Windows debug interpreter has no numpy; the Linux host suite runs these.
    np = None

if np is not None:
    from audit_lab10_cert import box, check_decision, check_trace, features, parse, quant, signed, weights


@unittest.skipIf(np is None, "numpy is not installed in this interpreter; the Linux host suite runs it")
class Lab10Test(unittest.TestCase):
    def test_round_and_limits(self):
        values = np.array([-3, 0, 1, 2, 3, 255, 300])
        self.assertEqual(quant(values, dict(M=1, shift=1)).tolist(), [0, 0, 1, 1, 2, 127, 127])
        self.assertEqual(quant(values, dict(M=1, shift=0)).tolist(), [0, 0, 1, 2, 3, 127, 127])
        for width in (8, 24, 32, 48):
            n = 2**(width-1)
            signed(np.array([-n, n-1]), width)
            for bad in (-n-1, n):
                with self.assertRaises(ValueError):
                    signed(np.array([bad]), width)
        # An overflowing partial sum cannot be rescued by a later cancellation.
        with self.assertRaises(ValueError):
            weights(dict(weight=[[1, -1]], bias=[2**31-1]))

    def test_causal_order_and_epoch_padding(self):
        layer = dict(weight=[[[2, 1]]], bias=[1], k=2, s=2, M=1, shift=0)
        fc = dict(weight=[[0]*30 + [-1, 2]]*16, bias=[0]*16, M=1, shift=0)
        head = dict(weight=[[1]*16, [-1]*16], bias=[0, 1])
        model = dict(convs=[layer], fc1=fc, fc2=head)
        x, u, h, z = features(model, np.array([1, 2, 3, 4]), 2)
        self.assertEqual(x[:, -2:].tolist(), [[0, 6], [6, 12]])
        self.assertEqual(u[:, 0].tolist(), [12, 24])
        self.assertEqual(h[:, 0].tolist(), [12, 18])
        self.assertEqual(z.tolist(), [[192, -191], [288, -287]])
        with self.assertRaises(ValueError):
            features(model, np.array([1, 2]), 1)

    def test_intervals_and_ties(self):
        model = dict(fc2=dict(weight=[[1, -1]+[0]*14, [0, 1]+[0]*14], bias=[1, 0]))
        u = np.array([5, 3]+[0]*14)
        h = np.array([5, 2]+[0]*14)
        b = box(model, u, h, 1)
        self.assertEqual(b[:2].tolist(), [[3, 6], [0, 3]])
        z = np.array([4, 2])
        with self.assertRaises(ValueError):
            check_decision(b, z, 0, True)
        check_decision(box(model, u, h, 2), z, 0, True)
        tie = np.array([[4, 4], [4, 4]])
        check_decision(tie, tie[:, 0], 0, False)
        for cls, cert in ((0, True), (1, False)):
            with self.assertRaises(ValueError):
                check_decision(tie, tie[:, 0], cls, cert)

    def test_parse_length_and_error(self):
        trace = b"START 1 2 3\n" + b"OUT 1 00000000\n"*9 + b"END hops=1\n"
        self.assertEqual(parse(trace, 2, 1)[0]["start"], [1, 2, 3])
        for bad in (trace[:-1].split(b"END")[0], trace + b"HALT\n",
                    trace.replace(b"00000000", b"xxxxxxxx"), trace + b"OUT 2 00000000\n"):
            with self.assertRaises(ValueError):
                parse(bad, 2, 1)

    def test_trace_rejects_stale_and_forged(self):
        model = dict(fc1=dict(M=1, shift=0),
                     fc2=dict(weight=[[0]*16, [0]*16], bias=[1, 0]))
        scan = [0, 1, 0, 0] + [0]*16 + [1, 1, 0, 0] + [-(1 << 22)]*16
        row = dict(start=[2, 1, 0], X=[[i, 0] for i in range(32)], H=[], BOX=[scan],
                   out=[0xf3000000, 0xf2000000, 2**31, 2**31, 0, 15, 0xf4000000, 0, 0])
        ref = np.zeros(32), np.zeros(16), np.zeros(16), np.array([1, 0])
        check_trace(row, model, 2, 0, ref, (0, 0, True))
        with self.assertRaisesRegex(ValueError, "epoch"):
            check_trace(row, model, 3, 0, ref, (0, 0, True))
        scan[20] += 1
        with self.assertRaisesRegex(ValueError, "margin"):
            check_trace(row, model, 2, 0, ref, (0, 0, True))
