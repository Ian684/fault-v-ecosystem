"""Small netlists and layouts for tests/layout_compare.py. The GDS files are written here, so reader and writer share no code."""
from collections import Counter
import importlib.util
from pathlib import Path
import struct
import sys
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
if importlib.util.find_spec("numpy"):
    import layout_compare as lc

LEF = """
MACRO inv
  SIZE 2 BY 3 ;
  PIN A
    DIRECTION INPUT ;
  END A
  PIN Y
    USE SIGNAL ;
    DIRECTION OUTPUT ;
  END Y
END inv
MACRO ram
  SIZE 10.5 BY 20 ;
  PIN d[0]
    DIRECTION INPUT ;
  END d[0]
  PIN q[0]
    DIRECTION OUTPUT ;
  END q[0]
  PIN q[1]
    DIRECTION OUTPUT ;
  END q[1]
END ram
"""
LIBERTY = """
  cell ("inv") {
    pin ("A") { }
    pin ("Y") {
      function : "(!A)";
  }
  cell ("buf") {
    pin ("X") {
      function : "(A)";
  }
  cell ("tie") {
    pin ("HI") {
      function : "1";
    pin ("LO") {
      function : "0";
  }
  cell ("aoi") {
    pin ("Y") {
      function : "(!A1&!B1) | (!A2&!B1)";
  }
  cell ("flop") {
    pin ("Q") {
      function : "IQ";
  }
"""
VERILOG = r"""
module other (a); input a; inv x (.A(a)); endmodule
module top (in, out, bus);
  input in;
  output [1:0] out;
  inout bus, \other.pin ;
  wire n1;
  inv u1 (.A(in), .Y(n1));
  inv \u2.a (.A(n1),
     .Y(out[0]));
  ram r (.d({n1, \weird[3] , in}), .q({out[1], n2}), .spare());
  ram half (.d({n1, , in}));
  inv u3 (.A(n2), .Y(\weird[3] ));
  assign bus = n2;
endmodule
"""
SPICE = """* extracted
.subckt inv A Y
X9 A Y other
.ends

.subckt ram d[0] d[1] d[2] q[0] q[1]
.ends
.subckt top bus in
+ out[0] out[1]
X9 out[0] a_1 inv
X1 in w5 a_1 bus out[1] ram
* the pins of the first cell are in the other order in its header
X3 bus w5 inv
X4 in a_1 inv
.ends
"""


def ring(sizes):
    """Rings of inverters: {name: (master, pins)}."""
    return {f"g{r}_{k}": ("inv", dict(A=f"n{r}_{k}", Y=f"n{r}_{(k + 1) % size}")) for r, size in enumerate(sizes) for k in range(size)}


@unittest.skipUnless(importlib.util.find_spec("numpy"), "needs numpy")
class Netlists(unittest.TestCase):
    def test_verilog(self):
        cells, ports, aliases = lc.verilog(VERILOG, "top")
        self.assertEqual(cells, {"u1": ("inv", dict(A="in", Y="n1")), "u2.a": ("inv", {"A": "n1", "Y": "out[0]"}), "u3": ("inv", {"A": "n2", "Y": "weird[3]"}),
                                 "half": ("ram", {"d[2]": "n1", "d[0]": "in"}), "r": ("ram", {"d[2]": "n1", "d[1]": "weird[3]", "d[0]": "in", "q[1]": "out[1]", "q[0]": "n2"})})
        self.assertEqual(ports, {"in": "input", "out[0]": "output", "out[1]": "output", "bus": "inout", "other.pin": "inout"})
        self.assertEqual(aliases, dict(bus="n2"))
        for old, new, reason in (("module top", "module tip", "no module top"), ("inv u3", "inv u1", "appears twice"), ("bus = n2", "{bus, x} = n2", "assignment")):
            with self.subTest(reason=reason), self.assertRaisesRegex(ValueError, reason):
                lc.verilog(VERILOG.replace(old, new), "top")

    def test_spice(self):
        cells, ports = lc.spice(SPICE, "top")
        self.assertEqual(ports, ["bus", "in", "out[0]", "out[1]"])
        self.assertEqual(cells["X9"], ("inv", dict(A="out[0]", Y="a_1")))
        self.assertEqual(cells["X1"], ("ram", {"d[0]": "in", "d[1]": "w5", "d[2]": "a_1", "q[0]": "bus", "q[1]": "out[1]"}))
        for old, new in (("X3 bus w5 inv", "R3 bus w5 inv"), ("X3 bus w5 inv", "X3 bus inv"), ("X3 bus", "X4 bus")):
            with self.subTest(new=new), self.assertRaisesRegex(ValueError, "not a cell with known pins"):
                lc.spice(SPICE.replace(old, new), "top")

    def test_the_same_circuit_with_other_names(self):
        left = dict(a=("inv", dict(A="in", Y="n1")), b=("inv", dict(A="n1", Y="out")), c=("nand", dict(A="n1", B="in", Y="x")), t=("tap", {}))
        right = dict(X1=("nand", dict(B="in", A="7", Y="9")), X2=("inv", dict(A="7", Y="out")), X4=("tap", {}), X3=("inv", dict(A="in", Y="7")))
        ports = ["in", "out"]
        self.assertEqual(lc.same_circuit(left, right, ports, ports) | dict(rounds=0), dict(cells=4, nets=4, pins=7, rounds=0, chosen_pairs=0))
        for name, new, reason in (
                ("X1", ("nand", dict(B="7", A="in", Y="9")), "without a partner"),              # two pins swapped
                ("X1", ("nand", dict(A="7", Y="9")), "without a partner"),                      # an open pin
                ("X1", ("nand", dict(B="in", A="7", Y="out")), "without a partner"),            # two nets joined
                ("X1", ("nor", dict(B="in", A="7", Y="9")), "other cells"),
                ("X4", ("inv", dict(A="in", Y="8")), "other cells")):
            with self.subTest(name=name, new=new), self.assertRaisesRegex(ValueError, reason):
                lc.same_circuit(left, right | {name: new}, ports, ports)
        with self.assertRaisesRegex(ValueError, "other ports"):
            lc.same_circuit(left, right, ports, ["in", "9"])
        with self.assertRaisesRegex(ValueError, "without a partner"):                           # the names of the ports count
            lc.same_circuit(dict(a=("inv", dict(A="in", Y="out"))), dict(a=("inv", dict(A="out", Y="in"))), ports, ports)

    def test_an_open_pin_is_equal_to_an_open_pin_only(self):
        one = lambda **pins: dict(a=("two", dict(A="in", **pins)))
        lc.same_circuit(one(Y="n"), one(), ["in"], ["in"])                                      # a net with one pin is an open pin
        lc.same_circuit(one(Y="n") | dict(b=("two", dict(A="n2", Y="n3"))), one() | dict(b=("two", {})), ["in"], ["in"])
        with self.assertRaises(ValueError):
            lc.same_circuit(one(Y="in"), one(), ["in"], ["in"])

    def test_cells_that_look_alike(self):
        # Every inverter of a ring sees the same, so the colours cannot tell one from the other. The pairs are chosen and the map is checked.
        shuffled = dict(reversed(ring([5, 3, 3]).items()))
        self.assertEqual(lc.same_circuit(ring([3, 5, 3]), shuffled, [], [])["chosen_pairs"], 3)
        # One ring of six and two rings of three have the same colours. They are not the same circuit.
        for left, right in (([6], [3, 3]), ([3, 3], [6]), ([4, 4, 5], [5, 5, 3])):
            with self.subTest(left=left, right=right), self.assertRaisesRegex(ValueError, "without a partner"):
                lc.same_circuit(ring(left), ring(right), [], [])

    def test_the_last_check_does_not_need_the_colours(self):
        # With a hash that gives every cell and net the same colour, the check of the final map must find the difference.
        self.enterContext(mock.patch.object(lc, "_mix", lambda values: values * lc.np.uint64(0)))
        chain = lambda first, second, start="in", end="out": dict(a=(first, dict(A=start, Y="n")), b=(second, dict(A="n", Y=end)))
        ports = ["in", "out"]
        lc.same_circuit(chain("inv", "buf"), chain("inv", "buf"), ports, ports)
        for other in (chain("buf", "inv"), chain("inv", "buf", "out", "in")):
            with self.subTest(other=other), self.assertRaisesRegex(ValueError, "wrong partner"):
                lc.same_circuit(chain("inv", "buf"), other, ports, ports)

    def test_what_the_cells_do(self):
        size, outputs, function = lc.library(LEF, LIBERTY)
        self.assertEqual((size, outputs), (dict(inv=(2000, 3000), ram=(10500, 20000)), dict(inv={"Y"}, ram={"q"})))
        self.assertEqual(function["inv"], dict(Y="(!A)"))
        for a1, a2, b1 in ((0, 0, 0), (1, 1, 0), (1, 0, 0), (0, 1, 1)):
            self.assertEqual(lc.value(function["aoi"]["Y"], dict(A1=a1, A2=a2, B1=b1)), int(not (a1 and a2 or b1)))
        for wrong in ("IQ", "__import__('os')", "A.real", "A+B", "A B[0]"):
            with self.subTest(function=wrong), self.assertRaisesRegex(ValueError, "not a gate"):
                lc.value(wrong, dict(A=1, B=1))

    def test_cones(self):
        _, _, function = lc.library(LEF, LIBERTY)
        outputs = dict(inv={"Y"}, buf={"X"}, tie={"HI", "LO"}, aoi={"Y"}, flop={"Q"}, ram={"q"})
        cells = dict(b1=("buf", dict(A="a", X="a1")), b2=("buf", dict(A="a1", X="a2")), one=("tie", dict(HI="one")), i=("inv", dict(A="q", Y="qn")),
                     g=("aoi", dict(A1="a2", A2="one", B1="qn", Y="y")), f=("flop", dict(D="y", CLK="clk", Q="q")), m=("ram", {"d[0]": "y", "q[1]": "z"}))
        logic = lc.Logic(cells, {}, dict(out="y", copy="z"), outputs, function)
        self.assertEqual([logic.source(net) for net in ("a2", "one", "out", "q", "copy", "nothing")],
                         [("port", "a"), 1, ("g", "Y"), ("f", "Q"), ("m", "q[1]"), ("port", "nothing")])
        inputs, table = logic.cone("out", set())
        self.assertEqual({frozenset(zip(inputs, bits)): value for bits, value in table.items()},
                         {frozenset({("port", "a"): a, ("f", "Q"): q}.items()): int(not (a or not q)) for a in (0, 1) for q in (0, 1)})
        self.assertEqual(logic.cone("out", {"i", "g"}), ([("g", "Y")], {(0,): 0, (1,): 1}))
        self.assertEqual(logic.cone("one", set()), ([], {(): 1}))
        # A port, a gate and a constant that are used twice.
        twice = lc.Logic(dict(i=("inv", dict(A="a", Y="an")), t=("tie", dict(HI="1", LO="0")), g=("aoi", dict(A1="an", A2="an", B1="0", Y="g")),
                              h=("aoi", dict(A1="g", A2="a", B1="0", Y="y"))), {}, {}, outputs, function)
        self.assertEqual(twice.source("0"), 0)
        self.assertEqual(twice.cone("y", set()), ([("port", "a")], {(0,): 1, (1,): 0}))
        with self.assertRaisesRegex(ValueError, "two drivers"):
            lc.Logic(cells | dict(i=("inv", dict(A="q", Y="y"))), {}, {}, outputs, function)


# ----- a layout as DEF text and as GDS bytes
DEF = r"""VERSION 5.8 ;
UNITS DISTANCE MICRONS 1000 ;
DIEAREA ( 0 0 ) ( 50000 40000 ) ;
COMPONENTS 5 ;
    - u1 inv + PLACED ( 1000 2000 ) N ;
    - u2 inv + SOURCE TIMING + PLACED ( 5000 2000 ) FS ;
    - a\[0\] inv + FIXED ( 9000 2000 ) S ;
    - u4 inv + PLACED ( 13000 2000 ) FN ;
    - r ram + FIXED ( 20000 10000 ) N ;
END COMPONENTS
PINS 2 ;
    - in + NET in + DIRECTION INPUT + USE SIGNAL
      + PORT
        + LAYER met2 ( -140 -1000 ) ( 140 1000 )
        + PLACED ( 3000 39000 ) N ;
    - VPWR + NET VPWR + SPECIAL + DIRECTION INOUT + USE POWER
      + PORT
        + LAYER met4 ( -800 -20000 ) ( 800 20000 )
        + LAYER met4 ( 9200 -20000 ) ( 10800 20000 )
        + FIXED ( 30000 20000 ) N ;
END PINS
SPECIALNETS 1 ;
    - VPWR ( * VPWR ) + USE POWER
      + ROUTED met4 1600 + SHAPE STRIPE ( 30000 0 ) ( 30000 40000 )
      NEW met1 480 + SHAPE FOLLOWPIN ( 1000 5000 ) ( 15000 5000 )
      NEW met3 0 + SHAPE STRIPE ( 30000 5000 ) via3_big ;
END SPECIALNETS
NETS 1 ;
    - in ( PIN in ) ( u1 A ) + USE SIGNAL
      + ROUTED met2 ( 3000 38000 ) ( * 20000 )
      NEW met2 ( 3000 20000 0 ) ( 3000 12000 0 )
      NEW met1 ( 3000 12000 ) ( 7000 * )
      NEW met1 ( 7000 12000 ) M1M2_PR
      NEW met1 ( 7000 12000 ) RECT ( -70 -345 70 0 ) ;
END NETS
END DESIGN
"""
SIZE = dict(inv=(2000, 3000), ram=(10500, 20000))


def record(kind, data=b"", form=0):
    return struct.pack(">HBB", len(data) + 4 + len(data) % 2, kind, form) + data + b"\0" * (len(data) % 2)


def real(value):
    """A GDS real of a whole number below 65536."""
    return bytes([64 + 4]) + (value << 40).to_bytes(7, "big") if value else bytes(8)


ints = lambda *numbers: struct.pack(f">{len(numbers)}i", *numbers)
short = lambda number: struct.pack(">H", number)


def box(layer, kind, x0, y0, x1, y1):
    return polygon(layer, kind, x0, y0, x1, y0, x1, y1, x0, y1, x0, y0)


def polygon(layer, kind, *points):
    return record(0x08) + record(0x0D, short(layer)) + record(0x0E, short(kind)) + record(0x10, ints(*points)) + record(0x11)


def path(layer, width, *points, ends=None, form=4):
    more = record(0x30, ints(ends[0])) + record(0x31, ints(ends[1])) if ends and form == 4 else b""
    form = record(0x21, short(form)) if ends or form != 4 else b""
    return record(0x09) + record(0x0D, short(layer)) + record(0x0E, short(20)) + form + record(0x0F, ints(width)) + more + record(0x10, ints(*points)) + record(0x11)


def placed(name, x, y, mirrored=False, angle=0, more=b""):
    turn = record(0x1A, short(0x8000 if mirrored else 0)) + more + (record(0x1C, real(angle)) if angle else b"") if mirrored or angle or more else b""
    return record(0x0A) + record(0x12, name.encode()) + turn + record(0x10, ints(x, y)) + record(0x11)


def label(text, layer, x, y):
    return record(0x0C) + record(0x0D, short(layer)) + record(0x16, short(5)) + record(0x17, short(0)) + record(0x10, ints(x, y)) + record(0x19, text.encode()) + record(0x11)


def stream(**structures):
    body = b"".join(record(0x05, bytes(24)) + record(0x06, name.encode()) + b"".join(parts) + record(0x07) for name, parts in structures.items())
    return record(0x00, short(600)) + record(0x01, bytes(24)) + record(0x02, b"lib") + record(0x03, bytes(16)) + body + record(0x04) + bytes(100)


TOP = [box(235, 4, 0, 0, 50000, 40000), placed("inv", 1000, 2000), placed("inv", 5000, 5000, mirrored=True), placed("inv", 11000, 5000, angle=180),
       placed("inv", 15000, 2000, mirrored=True, angle=180), placed("ram", 20000, 10000),
       box(69, 20, 2860, 38000, 3140, 40000), box(69, 16, 2860, 38000, 3140, 40000), label("in", 69, 3000, 39000),
       *(box(71, kind, x, 0, x + 1600, 40000) for x in (29200, 39200) for kind in (20, 16)), label("VPWR", 71, 30000, 20000),
       path(71, 1600, 30000, 0, 30000, 40000), box(68, 20, 1000, 4760, 15000, 5240), placed("VIA_via3_big", 30000, 5000),
       path(69, 140, 3000, 38000, 3000, 20000, ends=(70, 70)), path(69, 140, 3000, 12000, 3000, 20000, form=0), box(68, 20, 2930, 11930, 7070, 12070),
       placed("VIA_M1M2_PR", 7000, 12000), box(68, 20, 6930, 11655, 7070, 12000)]


@unittest.skipUnless(importlib.util.find_spec("numpy"), "needs numpy")
class Drawings(unittest.TestCase):
    def drawn(self, parts):
        return lc.gds(stream(top=parts, inv=[]), "top")[0]

    def test_the_same_drawing(self):
        self.assertEqual(lc.same_drawing(lc.def_drawing(DEF, SIZE), self.drawn(TOP)), dict(boxes=13, cells=5, vias=2, labels=2))
        self.assertEqual(lc.def_components(DEF)["a[0]"], ("inv", 9000, 2000, "S"))
        self.assertEqual(lc.def_pins(DEF)["VPWR"], ("INOUT", [(71, 29200, 0, 30800, 40000), (71, 39200, 0, 40800, 40000)]))

    def test_every_change_of_the_gds_is_refused(self):
        timed = lc.def_drawing(DEF, SIZE)
        for place in range(len(TOP)):
            with self.subTest(missing=place), self.assertRaisesRegex(ValueError, "the DEF alone has"):
                lc.same_drawing(timed, self.drawn(TOP[:place] + TOP[place + 1:]))
            with self.subTest(doubled=place), self.assertRaisesRegex(ValueError, "alone has"):
                lc.same_drawing(timed, self.drawn(TOP + [TOP[place]]))
        for new in (placed("inv", 1000, 2005), placed("inv", 1000, 2000, mirrored=True), placed("ram", 1000, 2000)):
            with self.subTest(new=new), self.assertRaisesRegex(ValueError, "the GDS alone has"):
                lc.same_drawing(timed, self.drawn([TOP[0], new, *TOP[2:]]))
        with self.assertRaisesRegex(ValueError, "the GDS alone has"):
            lc.same_drawing(timed, self.drawn(TOP + [label("in", 71, 30000, 20000)]))

    def test_what_a_def_file_cannot_have_is_refused(self):
        for new, reason in ((placed("inv", 1000, 2000, angle=90), "turned by 90"), (placed("inv", 1000, 2000, more=record(0x1B, real(2))), "magnified"),
                            (polygon(68, 20, 0, 0, 9, 0, 9, 9, 5, 9, 0, 0), "cannot have"), (polygon(68, 20, 0, 0, 9, 0, 9, 9, 0, 0), "cannot have"),
                            (polygon(68, 20, 0, 0, 9, 9, 9, 0, 0, 9, 0, 9), "cannot have"), (path(68, 140, 0, 0, 9, 9), "not straight"),
                            (path(68, 140, 0, 0, 9, 0, 9, 9), "cannot have"), (path(68, 140, 0, 0, 9, 0, 9, 9, 0, 9, 0, 0), "cannot have"),
                            (polygon(68, 20, 0, 0, 9, 0, 9, 9, 0, 9, 0, 9), "cannot have"),
                            (record(0x15) + record(0x0D, short(68)) + record(0x2A, short(20)) + record(0x10, ints(0, 0, 9, 0)) + record(0x11), "cannot have")):
            with self.subTest(reason=reason, new=new), self.assertRaisesRegex(ValueError, reason):
                self.drawn([new])

    def test_the_ends_of_paths(self):
        for new, ends in ((path(68, 140, 0, 0, 1000, 0), (0, 0)), (path(68, 140, 0, 0, 1000, 0, form=2), (70, 70)), (path(68, 140, 0, 0, 1000, 0, ends=(5, 30)), (5, 30))):
            with self.subTest(ends=ends):
                self.assertEqual(self.drawn([new]), Counter([((68, 20), -ends[0], -70, 1000 + ends[1], 70)]))
        for points, box in (((0, 1000, 0, 0), (-70, -30, 70, 1005)), ((0, 0, 0, 1000), (-70, -5, 70, 1030)), ((1000, 0, 0, 0), (-30, -70, 1005, 70))):
            with self.subTest(points=points):
                self.assertEqual(self.drawn([path(68, 140, *points, ends=(5, 30))]), Counter([((68, 20), *box)]))

    def test_a_def_that_is_not_understood_is_refused(self):
        for old, new, reason in (("MICRONS 1000", "MICRONS 2000", "units"), ("u1 inv + PLACED", "u1 inv + UNPLACED", "component"), ("2000 ) FS", "2000 ) E", "component"),
                                 ("COMPONENTS 5", "COMPONENTS 6", "component"), ("PINS 2", "PINS 3", "pin that"), ("( 3000 12000 ) ( 7000 * )", "( 3000 12000 ) ( 7000 * ) M1M2_PR", "NETS: a wire"),
                                 ("NEW met3 0 + SHAPE STRIPE", "NEW met3 TAPER", "SPECIALNETS: a wire")):
            with self.subTest(new=new), self.assertRaisesRegex(ValueError, reason):
                lc.def_drawing(DEF.replace(old, new), SIZE)

    def test_cells_of_a_library(self):
        one = lambda *parts: lc.gds(stream(cell=parts))[1]["cell"]
        square = one(polygon(68, 20, 0, 0, 90, 0, 90, 50, 40, 50, 40, 90, 0, 90, 0, 0))
        same = polygon(68, 20, 40, 90, 40, 50, 60, 50, 90, 50, 90, 50, 90, 0, 0, 0, 0, 90, 40, 90)       # another start, the other way round, needless corners
        self.assertEqual(square, one(same))
        for other in (polygon(69, 20, 0, 0, 90, 0, 90, 50, 40, 50, 40, 90, 0, 90, 0, 0), polygon(68, 16, 0, 0, 90, 0, 90, 50, 40, 50, 40, 90, 0, 90, 0, 0),
                      polygon(68, 20, 0, 0, 90, 0, 90, 50, 45, 50, 45, 90, 0, 90, 0, 0), path(68, 20, 0, 0, 90, 0)):
            self.assertNotEqual(square, one(other))
        self.assertEqual(list(one(same, same).values()), [2])
        self.assertEqual(square, one(same[:-4] + record(0x2B, short(1)) + record(0x2C, b"a note") + record(0x11)))      # a property is not a shape
        self.assertEqual(one(path(68, 20, 0, 0, 90, 0)), one(path(68, 20, 0, 0, 90, 0, form=0)))        # square ends are the default
        self.assertNotEqual(one(path(68, 20, 0, 0, 90, 0)), one(path(68, 20, 0, 0, 90, 0, form=2)))
        # Two corners that are both written twice must not hide that they are different.
        twice = lambda x: one(polygon(68, 20, 0, 0, x, 0, x, 0, x, 90, 0, 90, 0, 0))
        self.assertNotEqual(twice(90), twice(80))

    def test_shapes_inside_other_cells(self):
        _, cells = lc.gds(stream(leaf=[box(71, 20, 0, 0, 10, 30), box(70, 20, 0, 0, 9, 9)], other=[box(70, 20, 0, 0, 9, 9)],
                                 middle=[placed("leaf", 100, 0, angle=90), placed("leaf", 0, 0, mirrored=True), placed("other", 0, 0, angle=45)],
                                 outer=[placed("middle", 1000, 500, mirrored=True, angle=270), box(71, 20, 1, 2, 3, 4)], odd=[placed("leaf", 0, 0, angle=45)], big=[placed("leaf", 0, 0, more=record(0x1B, real(2)))],
                                 row=[record(0x0B) + record(0x12, b"leaf") + record(0x13, short(2) + short(1)) + record(0x10, ints(0, 0, 20, 0, 0, 30)) + record(0x11)],
                                 wire=[path(71, 20, 0, 0, 90, 0)]))
        self.assertEqual(lc.inside(cells, "outer"), {"outer", "middle", "leaf", "other"})
        boxes = lambda name: sorted((min(x for x, _ in ring), min(y for _, y in ring), max(x for x, _ in ring), max(y for _, y in ring)) for ring in lc.flat(cells, name, (71, 20)))
        self.assertEqual(boxes("middle"), [(0, -30, 10, 0), (70, 0, 100, 10)])
        # Mirror about the x axis: (x, -y). Then 270 degrees: (x, y) -> (y, -x). Together (x, y) -> (-y, -x).
        self.assertEqual(boxes("outer"), [(1, 2, 3, 4), (990, 400, 1000, 430), (1000, 490, 1030, 500)])
        for name, reason in (("odd", "odd angle"), ("big", "magnified"), ("row", "an array"), ("wire", "not a polygon")):
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, reason):
                lc.flat(cells, name, (71, 20))

    def test_metal_that_only_one_side_has(self):
        square = lambda x0, y0, x1, y1: [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
        corner = [(0, 0), (90, 0), (90, 50), (40, 50), (40, 90), (0, 90)]
        self.assertEqual(lc.uncommon([corner], [square(0, 0, 90, 50), square(0, 20, 40, 90)]), [])
        self.assertEqual(lc.uncommon([corner], [square(0, 0, 90, 50)]), [(0, 50, 40, 90)])
        self.assertEqual(lc.uncommon([square(0, 0, 90, 50)], [corner]), [(0, 50, 40, 90)])


if __name__ == "__main__":
    unittest.main()
