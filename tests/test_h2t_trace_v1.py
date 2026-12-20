import unittest

from h2t_trace_v1 import parse_trace
from run_h2t_trace import compare, reference, spike_events


RET = '0 00000000 00500093 3 1 00000005 00000000 0 0 00000000 00000000 0 00000000 00000000 00000000 0 00000000 1 -'
IRQ = ('0 00000040 00000000 3 0 00000000 00000000 0 0 00000000 00000000 0 00000000 00000040 00000000 '
       '1 80000007 0 341=00000040,342=80000007,343=00000000,300=00001880')
END = '1 00000004 00100073 3 0 00000000 00000000 0 0 00000000 00000000 1 00000003 00000004 00000004 0 00000000 1 -'
LOAD = '0 00000000 00208503 3 10 00000078 10000000 4 0 12785678 00000000 0 00000000 00000000 00000000 0 00000000 1 -'


def change(line, i, value):
    parts = line.split()
    parts[i] = value
    return ' '.join(parts)


def pair(pc, word, effects=''):
    return f'core   0: 0x{pc:08x} (0x{word:08x}) disasm\ncore   0: 3 0x{pc:08x} (0x{word:08x}){effects}\n'


LOG = ''.join(pair(pc, 0x13) for pc in [0x1000, 0x1004, 0x1008, 0x100c, 0x1010,
                                        0x80001000, 0x80001004, 0x80001008, 0x8000100c])
LOG += pair(0x80000000, 0x00500093, ' x1  0x00000005')
LOG += """core   0: 0x80000004 (0x00100073) ebreak
core   0: exception trap_breakpoint, epc 0x80000004
core   0:           tval 0x80000004
"""


class TraceTests(unittest.TestCase):
    def test_spike_device_exclusions(self):
        from run_h2t_spike import DATA, effects as isa_effects
        from run_h2t_trace import effects as trace_effects
        self.assertEqual(isa_effects(['mem', hex(DATA)])[2], ('read', DATA))
        trace_effects(['x1', '0', 'mem', '0x02004000'], 0x2083)
        for addr in (0x20001000, 0x20001400, 0x20001404, 0x20001408, 0x2000140C,
                     0x20001410, 0x200018C0, 0x20000108, 0x20000208, 0x0C000004):
            with self.subTest(addr=hex(addr)):
                with self.assertRaisesRegex(ValueError, 'outside Spike'):
                    isa_effects(['mem', hex(addr)])
                with self.assertRaisesRegex(ValueError, 'outside trace'):
                    trace_effects(['x1', '0', 'mem', hex(addr)], 0x2083)

    def test_events(self):
        a, b = parse_trace(RET+'\n'+END+'\n')
        self.assertEqual((a.rd, a.value, b.trap, b.tval), (1, 5, 1, 4))
        self.assertEqual(parse_trace(IRQ)[0].writes[1], (0x342, 0x80000007))
        self.assertEqual(parse_trace(LOAD)[0].rd, 10)

    def test_format(self):
        for text in ['', RET[:-2], RET+' -', END, RET+'\n'+RET, RET+'\n\n'+END]:
            with self.subTest(text=text), self.assertRaises(ValueError):
                parse_trace(text)

    def test_fields(self):
        for i, bad in [(0, '0x0'), (1, '1'), (2, '0000000x'), (3, '1'), (4, '32'), (4, '0'),
                       (6, '00000001'), (11, '2'), (14, '00000001'), (18, '340=1'), (18, 'abg=00000000')]:
            with self.subTest(i=i), self.assertRaises(ValueError):
                parse_trace(change(RET, i, bad))

    def test_entry(self):
        for i, bad in [(2, '00000013'), (4, '1'), (11, '1'), (13, '00000044'), (16, '00000007'),
                       (17, '1'), (18, '-'), (18, IRQ.split()[-1].replace('341=', '342='))]:
            with self.subTest(i=i), self.assertRaises(ValueError):
                parse_trace(change(IRQ, i, bad))

    def test_enabled_lanes(self):
        ref = parse_trace(change(LOAD, 9, '00780000'))  # Spike supplies only the enabled byte
        compare(change(LOAD, 9, 'ff780000'), ref)
        with self.assertRaisesRegex(ValueError, 'rdata'):
            compare(change(LOAD, 9, 'ff790000'), ref)

    def test_differential(self):
        ref = reference('simple', [0x00500093, 0x00100073], LOG)
        compare(RET+'\n'+END, ref)
        for trace in [RET, RET+'\n'+change(END, 14, '00000008'), change(RET, 5, '00000001')+'\n'+END]:
            with self.assertRaises(ValueError):
                compare(trace, ref)

    def test_spike_incomplete_or_corrupt(self):
        for log in [LOG.split('exception')[0], LOG.replace('3 0x80000000', '3 0x80000004'),
                    LOG.replace('tval', 'other'), LOG.replace('3 0x80000000', '0 0x80000000')]:
            with self.assertRaises(ValueError):
                list(spike_events(log))
