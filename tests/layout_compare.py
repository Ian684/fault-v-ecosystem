"""Netlists and placements of a finished layout, read and compared without any tool of the chip flow.

  verilog, spice             {cell: (master, {pin: net})} of the top module or subcircuit, bus pins as pin[bit]
  same_circuit               is one netlist the other one with other names? The answer is a checked map of all cells and nets
  library, Logic             what the cells do, and what drives a net when buffers count as wires
  def_drawing, gds           every cell, via, wire, patch, pin and label of a DEF file and of a GDS file, in the same terms
  same_drawing               do the two files draw the same?
"""
from collections import Counter
import re
from struct import unpack

import numpy as np

_CELL = re.compile(r"^\s*(\w+)\s+(\\\S+ |\w+)\s*\((\s*\..*?)\);", re.M | re.S)
_PIN = re.compile(r"\.(\w+)\s*\(([^()]*)\)")


def _name(text):
    return text.strip().lstrip("\\")


def verilog(text, top):
    """The cells of a flat module, and its ports as {port bit: direction}."""
    body = re.search(rf"^module {top}\b.*?^endmodule", text, re.M | re.S)
    if not body:
        raise ValueError(f"no module {top}")
    text, ports, cells = body[0], {}, {}
    for kind, high, low, names in re.findall(r"^\s*(input|output|inout)\s+(?:\[(\d+):(\d+)\]\s*)?([^;]+);", text, re.M):
        for name in names.split(","):
            bits = range(int(low), int(high) + 1) if high else [None]
            ports |= {_name(name) + ("" if bit is None else f"[{bit}]"): kind for bit in bits}
    for master, name, inside in _CELL.findall(text):
        pins = {}
        for pin, value in _PIN.findall(inside):
            if "{" not in value:
                if value.strip():
                    pins[pin] = _name(value)
                continue
            nets = value.strip().strip("{}").split(",")
            pins |= {f"{pin}[{len(nets) - 1 - place}]": _name(net) for place, net in enumerate(nets) if net.strip()}
        if _name(name) in cells:
            raise ValueError(f"cell {name} appears twice")
        cells[_name(name)] = master, pins
    aliases = {_name(a): _name(b) for a, b in re.findall(r"^\s*assign\s+(\S+)\s*=\s*(\S+?)\s*;", text, re.M)}
    if text.count("assign ") != len(aliases):
        raise ValueError("an assignment was not understood")
    return cells, ports, aliases


def spice(text, top):
    """The cells of a subcircuit whose parts are other subcircuits, and its port names."""
    pins, cells, inside = {}, {}, None
    for line in re.sub(r"\n\+", " ", text).splitlines():
        words = line.split()
        if not words or words[0][0] == "*":
            continue
        if words[0].lower() == ".subckt":
            inside = words[1]
            pins[inside] = words[2:]
        elif words[0].lower() == ".ends":
            inside = None
        elif inside == top:
            name, *nets, master = words
            if name[0] not in "Xx" or len(nets) != len(pins[master]) or name in cells:
                raise ValueError(f"not a cell with known pins: {line[:80]}")
            cells[name] = master, dict(zip(pins[master], nets))
    return cells, pins[top]


# ----- is it the same circuit?
_MIX = (np.uint64(0xBF58476D1CE4E5B9), np.uint64(0x94D049BB133111EB))


def _mix(values):
    values = values + np.uint64(0x9E3779B97F4A7C15)
    values = (values ^ values >> np.uint64(30)) * _MIX[0]
    values = (values ^ values >> np.uint64(27)) * _MIX[1]
    return values ^ values >> np.uint64(31)


class _Graph:
    """Cells and nets as arrays. Colours start from the masters and the port names, which both netlists must share."""

    def __init__(self, cells, ports, number, wanted):
        self.cells, nets, cell_of, pin_of, net_of = list(cells), {}, [], [], []
        for row, (master, pins) in enumerate(cells.values()):
            for pin in wanted[master]:
                net = pins.get(pin)
                if net is None:                             # an unused pin sits on a net of its own
                    net = (row, pin)
                cell_of.append(row)
                pin_of.append(number(pin))
                net_of.append(nets.setdefault(net, len(nets)))
        self.nets, port_set = list(nets), set(ports)
        self.cell_of, self.net_of = np.array(cell_of, np.int64), np.array(net_of, np.int64)
        self.pin = _mix(np.array(pin_of, np.uint64))
        self.master = np.array([number(master) for master, _ in cells.values()], np.uint64)
        self.port = np.array([number(("port", net)) if net in port_set else 0 for net in nets], np.uint64)
        self.cell_colour, self.net_colour = _mix(self.master), _mix(self.port)
        self.by_net = np.argsort(self.net_of, kind="stable")
        self.net_start = np.flatnonzero(np.diff(self.net_of[self.by_net], prepend=-1))
        self.cell_start = np.flatnonzero(np.diff(self.cell_of, prepend=-1))

    def refine(self):
        """One round: a net sees the cells on it, then a cell sees its nets. The order of the cells does not count."""
        seen = _mix(self.cell_colour[self.cell_of] ^ self.pin)
        self.net_colour = _mix(self.net_colour + np.add.reduceat(seen[self.by_net], self.net_start))
        seen = _mix(self.net_colour[self.net_of] ^ self.pin)
        self.cell_colour = _mix(self.cell_colour + np.add.reduceat(seen, self.cell_start))


def _settle(graphs):
    """Refine until the colours split no further. Both netlists must have the same colours after every round."""
    kinds = rounds = 0
    while True:
        for graph in graphs:
            graph.refine()
        rounds += 1
        for part, names in (("cell_colour", "cells"), ("net_colour", "nets")):
            left, right = (np.sort(getattr(graph, part)) for graph in graphs)
            if not np.array_equal(left, right):
                odd = [sorted(str(getattr(graph, names)[i]) for i in np.flatnonzero(~np.isin(getattr(graph, part), other)))
                       for graph, other in zip(graphs, (right, left))]
                raise ValueError(f"{names} without a partner: {len(odd[0])} and {len(odd[1])}, for example {odd[0][:3]} and {odd[1][:3]}")
        now = sum(len(np.unique(colour)) for colour in (graphs[0].cell_colour, graphs[0].net_colour))
        if now == kinds:
            return rounds
        kinds = now


def same_circuit(left, right, left_ports, right_ports):
    """Refuse two netlists that differ in more than the names of cells and inner nets. Every pin of the final map is checked."""
    numbers = {}
    number = lambda key: numbers.setdefault(key, len(numbers) + 1)
    count = [Counter(master for master, _ in cells.values()) for cells in (left, right)]
    if count[0] != count[1]:
        raise ValueError(f"other cells: {dict(count[0] - count[1])} against {dict(count[1] - count[0])}")
    if set(left_ports) != set(right_ports):
        raise ValueError(f"other ports: {sorted(set(left_ports) ^ set(right_ports))[:5]}")
    wanted = {master: set() for master in count[0]}
    for cells in (left, right):
        for master, pins in cells.values():
            wanted[master].update(pins)
    wanted = {master: sorted(pins) for master, pins in wanted.items() if pins}
    graphs = [_Graph({name: cell for name, cell in cells.items() if cell[0] in wanted}, ports, number, wanted)
              for cells, ports in ((left, left_ports), (right, right_ports))]
    rounds, chosen = _settle(graphs), 0
    while True:
        a, b = graphs
        order = [np.argsort(graph.cell_colour, kind="stable") for graph in graphs]
        partner = np.empty(len(a.cells), np.int64)
        partner[order[0]] = order[1]
        # Pins are in the same order in every cell of a master, so pin k of a cell belongs to pin k of its partner.
        size = np.diff(np.append(b.cell_start, len(b.cell_of)))
        first = np.repeat(b.cell_start[partner], size[partner])
        place = np.arange(len(a.cell_of)) - np.repeat(a.cell_start, size[partner])
        net = np.full(len(a.nets), -1)
        net[a.net_of] = b.net_of[first + place]
        wrong = net[a.net_of] != b.net_of[first + place]
        if not wrong.any():
            # Both have the same number of nets, so a map that fits every pin is one to one. This does not rely on the colours any more.
            if (a.port != b.port[net]).any() or (a.master != b.master[partner]).any():
                raise ValueError("a port or a cell has the wrong partner")
            return dict(cells=sum(count[0].values()), nets=len(a.nets), pins=len(a.cell_of), rounds=rounds, chosen_pairs=chosen)
        # Cells that look alike were paired the wrong way round. Give one of them a partner with which the rest still fits, and look again.
        one, before, chosen = a.cell_of[wrong][0], [(graph.cell_colour, graph.net_colour) for graph in graphs], chosen + 1
        for other in np.flatnonzero(b.cell_colour == a.cell_colour[one]):
            for graph, (cells, nets), cell in zip(graphs, before, (one, other)):
                graph.cell_colour, graph.net_colour = cells.copy(), nets
                graph.cell_colour[cell] = _mix(np.array([number(("chosen", chosen))], np.uint64))[0]
            try:
                rounds += _settle(graphs)
                break
            except ValueError as error:
                reason = error
        else:
            raise reason


# ----- what the cells do
def library(lef, liberty):
    """({cell: (width, height)} in nm, {cell: output pins}, {cell: {output pin: function}}) from the PDK."""
    size, outputs, function, cell, pin = {}, {}, {}, None, None
    for block in re.split(r"^MACRO ", lef, flags=re.M)[1:]:
        cell = block.split(None, 1)[0]
        width, height = re.search(r"^\s*SIZE\s+(\S+)\s+BY\s+(\S+)\s*;", block, re.M).groups()
        size[cell] = round(1000 * float(width)), round(1000 * float(height))
        outputs[cell] = {name.split("[")[0] for name, way in re.findall(r"^\s*PIN (\S+)\n(?:(?!\s*PIN ).*\n)*?\s*DIRECTION (\w+)", block, re.M)
                         if way == "OUTPUT"}
    for kind, name, value in re.findall(r'^\s*(cell|pin|function)\s*(?:\("(\w+)"\)|: "([^"]*)")', liberty, re.M):
        if kind == "cell":
            cell, pin = name, None
        elif kind == "pin":
            pin = name
        else:
            function.setdefault(cell, {})[pin] = value
    return size, outputs, function


def value(function, pins):
    """A liberty function for pin values 0 and 1. A flop output (IQ) has no value of its own."""
    if not re.fullmatch(r"[\w&|!() ]+", function) or "IQ" in function:
        raise ValueError(f"not a gate: {function}")
    text = re.sub(r"[A-Za-z_]\w*", lambda name: str(int(pins[name[0]])), function).replace("!", "~")
    return eval(text, {"__builtins__": {}}) & 1             # digits and & | ~ ( ) only

class Logic:
    """A netlist with buffers as wires and tie cells as constants."""

    def __init__(self, cells, ports, aliases, outputs, function):
        self.cells, self.ports, self.aliases, self.outputs, self.function, self.driver = cells, ports, aliases, outputs, function, {}
        self.wire = {(master, pin): what.strip("()") for master, pins in function.items() for pin, what in pins.items() if what.strip("()") in ("A", "0", "1")}
        for name, (master, pins) in cells.items():
            for pin, net in pins.items():
                if pin.split("[")[0] in outputs[master]:
                    if self.driver.setdefault(net, (name, pin)) != (name, pin):
                        raise ValueError(f"net {net} has two drivers")

    def source(self, net):
        """What drives this net: 0, 1, (cell, pin) or ("port", name)."""
        while True:
            net = self.aliases.get(net, net)
            if net not in self.driver:
                return "port", net
            name, pin = self.driver[net]
            master, pins = self.cells[name]
            what = self.wire.get((master, pin))
            if what != "A":
                return int(what) if what else (name, pin)
            net = pins["A"]

    def cone(self, net, stop):
        """The gates in front of a net as (inputs, {values: output}); the cells in `stop`, flops and ports are its inputs."""
        inputs, order = [], []

        def visit(source):
            if source in (0, 1) or source in inputs or source in [gate for gate, _ in order]:
                return
            name, pin = source
            what = "" if name == "port" else self.function.get(self.cells[name][0], {}).get(pin, "IQ")
            if name == "port" or name in stop or "IQ" in what:
                inputs.append(source)
                return
            sources = {pin: self.source(net) for pin, net in self.cells[name][1].items() if re.search(rf"\b{pin}\b", what)}
            for one in sources.values():
                visit(one)
            order.append((source, (what, sources)))

        end, table = self.source(net), {}
        visit(end)
        for number in range(1 << len(inputs)):
            known = {source: number >> bit & 1 for bit, source in enumerate(inputs)} | {0: 0, 1: 1}
            for gate, (what, sources) in order:
                known[gate] = value(what, {pin: known[one] for pin, one in sources.items()})
            table[tuple(known[source] for source in inputs)] = known[end]
        return inputs, table


# ----- the drawing
# A drawing is a Counter of placed cells (name, x, y, turn), boxes (layer, x0, y0, x1, y1) and labels (text, layer, x, y).
# Every wire is a box, so it does not matter whether a file has it as a path or as a polygon. Lengths are in nm.
_LAYER = dict(li1=67, met1=68, met2=69, met3=70, met4=71, met5=72)
_WIDTH = dict(li1=170, met1=140, met2=140, met3=300, met4=300, met5=1600)      # of a wire whose width the DEF does not give
_DRAWING, _PIN_SHAPE, _LABEL, _OUTLINE = 20, 16, 5, (235, 4)
_TURN = {(False, 0): "N", (False, 180): "S", (True, 0): "FS", (True, 180): "FN"}
_QUARTER = {0: (1, 0), 90: (0, 1), 180: (-1, 0), 270: (0, -1)}                  # cosine and sine
_POINT = r"\( (-?\d+|\*) (-?\d+|\*)(?: (\d+))? \)"
_WIRE = re.compile(rf"^\s*(?:NEW|\+ ROUTED) (\w+)(?: (\d+) \+ SHAPE \w+)? {_POINT}(?: {_POINT}| ([A-Za-z]\w+)| RECT \( (\S+) (\S+) (\S+) (\S+) \))\s*;?$", re.M)
_BOUNDARY, _PATH, _CELL_REF, _TEXT = 0x08, 0x09, 0x0A, 0x0C                     # element records of GDS


def _box(layer, x0, y0, x1, y1):
    return layer, min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1)


def _wire(layer, width, points, start, end):
    """The box of a straight wire that goes on for `start` and `end` behind its end points."""
    x0, y0, x1, y1 = points
    half = width // 2
    if x0 == x1:
        up = 1 if y1 > y0 else -1
        return _box(layer, x0 - half, y0 - up * start, x0 + half, y1 + up * end)
    if y0 != y1:
        raise ValueError("a wire that is not straight")
    right = 1 if x1 >= x0 else -1
    return _box(layer, x0 - right * start, y0 - half, x1 + right * end, y0 + half)


def _section(text, name):
    part = text[text.index(f"\n{name} "):text.index(f"\nEND {name}")]
    return part, int(part.split(None, 2)[1])


def def_pins(text):
    """{pin: (direction, its boxes)} of a DEF file, with the number of the metal layer."""
    part, count = _section(text, "PINS")
    pins = {}
    for block in re.split(r"^\s*- ", part, flags=re.M)[1:]:
        (x, y), = {(int(a), int(b)) for a, b in re.findall(r"(?:PLACED|FIXED) \( (-?\d+) (-?\d+) \) N\b", block)}
        pins[_name(block.split(None, 1)[0])] = re.search(r"DIRECTION (\w+)", block)[1], [
            _box(_LAYER[layer], x + int(x0), y + int(y0), x + int(x1), y + int(y1))
            for layer, x0, y0, x1, y1 in re.findall(r"LAYER (\w+) \( (\S+) (\S+) \) \( (\S+) (\S+) \)", block)]
    if len(pins) != count:
        raise ValueError("a pin that was not understood")
    return pins


def def_components(text):
    """{name: (master, x, y, turn)} of a DEF file."""
    part, count = _section(text, "COMPONENTS")
    placed = {name.replace("\\", ""): (master, int(x), int(y), turn) for name, master, x, y, turn in re.findall(
        r"^\s*- (\S+) (\S+)\s[^;]*?\+ (?:PLACED|FIXED) \( (-?\d+) (-?\d+) \) ([NSF]+)\b", part, re.M)}
    if len(placed) != count:
        raise ValueError("a component without a place, or turned by 90 degrees")
    return placed


def def_drawing(text, size):
    """The drawing of a DEF file. `size` has the size of every master."""
    if "\nUNITS DISTANCE MICRONS 1000 ;" not in text:
        raise ValueError("units")
    outline = re.search(r"^DIEAREA \( (-?\d+) (-?\d+) \) \( (-?\d+) (-?\d+) \) ;", text, re.M).groups()
    drawn = Counter([_box(_OUTLINE, *map(int, outline))])
    for master, x, y, turn in def_components(text).values():
        width, height = size[master]
        drawn[master, x + width * (turn in ("S", "FN")), y + height * (turn in ("S", "FS")), turn] += 1
    for name, (_, boxes) in def_pins(text).items():
        for metal, *box in boxes:
            drawn.update([((metal, _DRAWING), *box), ((metal, _PIN_SHAPE), *box), (name, (metal, _LABEL), (box[0] + box[2]) // 2, (box[1] + box[3]) // 2)])
    for section in ("SPECIALNETS", "NETS"):
        part, count = _section(text, section)[0], 0
        for layer, width, x0, y0, start, x1, y1, end, via, *corners in _WIRE.findall(part):
            count += 1
            x0, y0 = int(x0), int(y0)
            if via:
                drawn["VIA_" + via, x0, y0, "N"] += 1
            elif corners[0]:
                a, b, c, d = map(int, corners)
                drawn[_box((_LAYER[layer], _DRAWING), x0 + a, y0 + b, x0 + c, y0 + d)] += 1
            else:
                more = 0 if width else _WIDTH[layer] // 2    # a wire of the router goes on for half its width
                points = x0, y0, x0 if x1 == "*" else int(x1), y0 if y1 == "*" else int(y1)
                drawn[_wire((_LAYER[layer], _DRAWING), int(width or _WIDTH[layer]), points, int(start or more), int(end or more))] += 1
        if count != part.count("\n      NEW ") + part.count("+ ROUTED "):
            raise ValueError(f"{section}: a wire that was not understood")
    return drawn


def _turn(element):
    """(mirrored, angle in degrees) of a placed cell. An angle is a GDS real: excess-64 exponent of 16 and 56 bits of fraction."""
    real = element.get(0x1C, bytes(8))
    return element.get(0x1A, b"\0")[0] & 0x80 != 0, int.from_bytes(real[1:], "big") / 2 ** 56 * 16.0 ** ((real[0] & 127) - 64)


def _drawn(element):
    """One element of a GDS file in the terms of a drawing."""
    kind, points = next(iter(element)), unpack(f">{len(element[0x10]) // 4}i", element[0x10])
    if kind == _CELL_REF:
        if 0x1B in element or _turn(element) not in _TURN:
            raise ValueError("a cell that is magnified or turned by 90 degrees")
        return element[0x12].rstrip(b"\0").decode(), *points, _TURN[_turn(element)]
    layer = tuple(int.from_bytes(element.get(part, b""), "big") for part in (0x0D, 0x16 if kind == _TEXT else 0x0E))
    if kind == _TEXT:
        return element[0x19].rstrip(b"\0").decode(), layer, *points
    if kind == _BOUNDARY:
        x0, y0, x1, y1, x2, y2, x3, y3, *end = points
        if end == [x0, y0] and (x1, y1, x3, y3) in ((x2, y0, x0, y2), (x0, y2, x2, y0)):
            return _box(layer, x0, y0, x2, y2)
    if kind == _PATH and len(points) == 4:
        path, width = element.get(0x21, b"\0\0")[1], int.from_bytes(element[0x0F], "big")
        more = {0: (0, 0), 2: (width // 2, width // 2), 4: [int.from_bytes(element.get(k, b""), "big", signed=True) for k in (0x30, 0x31)]}[path]
        return _wire(layer, width, points, *more)
    raise ValueError(f"an element that a DEF file cannot have: {kind}, {points[:8]}")


def _ring(points):
    """A polygon without needless corners, from its lowest corner, always the same way round."""
    ring = list(zip(points[:-2:2], points[1:-2:2]))
    ring = [a for a, b in zip(ring, ring[1:] + ring[:1]) if a != b]
    ring = [b for a, b, c in zip(ring[-1:] + ring, ring, ring[1:] + ring[:1]) if (b[0] - a[0]) * (c[1] - b[1]) != (b[1] - a[1]) * (c[0] - b[0])]
    at = ring.index(min(ring))
    ring = ring[at:] + ring[:at]
    return tuple(ring if ring[1] < ring[-1] else ring[:1] + ring[:0:-1])


def gds(data, top=None):
    """The drawing of the structure `top` of a GDS file, and {other structure: Counter of its elements}."""
    at, cells, here, element = 0, {}, None, None
    while at < len(data):
        size, kind = data[at] << 8 | data[at + 1], data[at + 2]
        if kind == 0x06:                                    # name of a structure
            here = data[at + 4:at + size].rstrip(b"\0").decode()
            cells[here] = Counter()
        elif kind in (_BOUNDARY, _PATH, _CELL_REF, _TEXT, 0x0B, 0x15, 0x2D):
            element = {kind: b""}
        elif kind == 0x11:                                  # end of an element
            if here == top:
                cells[here][_drawn(element)] += 1
            else:
                corners = unpack(f">{len(element[0x10]) // 4}i", element.pop(0x10))
                if element.get(0x21) == b"\0\0":
                    del element[0x21]                       # square path ends, also when nothing is said
                head = tuple((k, v.rstrip(b"\0") if k == 0x12 else v) for k, v in element.items())
                cells[here][head, _ring(corners) if _BOUNDARY in element else corners] += 1
            element = None
        elif element is not None and kind not in (0x2B, 0x2C):      # everything but properties
            element[kind] = data[at + 4:at + size]
        if size < 4:
            break
        at += size
    return cells.pop(top) if top else None, cells


def inside(cells, name):
    """The structures that a structure is built of, with itself."""
    found, new = set(), {name}
    while new:
        found |= new
        new = {dict(head)[0x12].decode() for cell in new for head, _ in cells[cell] if 0x12 in dict(head)} - found
    return found


def flat(cells, name, layer):
    """The polygons of one (layer, type) in a structure and in all structures inside it."""
    on_layer = lambda head: (head.get(0x0D), head.get(0x0E)) == tuple(bytes([0, number]) for number in layer)

    def walk(name, move):
        for head, points in cells[name]:
            head, (a, b, c, d, x, y) = dict(head), move
            if on_layer(head):
                if _BOUNDARY not in head:
                    raise ValueError(f"{name}: a shape that is not a polygon")
                yield [(a * u + b * v + x, c * u + d * v + y) for u, v in points]
            elif 0x12 in head and head[0x12].decode() in used:
                (mirrored, angle), (u, v) = _turn(head), points[:2]
                if _CELL_REF not in head or 0x1B in head or angle not in _QUARTER:
                    raise ValueError(f"{name}: an array, or a cell that is magnified or turned by an odd angle")
                (cos, sin), flip = _QUARTER[angle], -1 if mirrored else 1
                e, f, g, h = cos, -sin * flip, sin, cos * flip      # mirror, then turn, then move
                yield from walk(head[0x12].decode(), (a * e + b * g, a * f + b * h, c * e + d * g, c * f + d * h, a * u + b * v + x, c * u + d * v + y))
    has = {cell for cell in cells if any(on_layer(dict(head)) for head, _ in cells[cell])}
    used = {cell for cell in inside(cells, name) if inside(cells, cell) & has}
    return list(walk(name, (1, 0, 0, 1, 0, 0)))


def uncommon(left, right):
    """The parts of a plane that only one of two lists of polygons covers, as boxes. All edges are straight up or across."""
    xs, ys = (sorted({corner[axis] for ring in left + right for corner in ring}) for axis in (0, 1))

    def covers(rings, x, y):
        return any(sum((a[1] > y) != (b[1] > y) and x < a[0] for a, b in zip(ring, ring[1:] + ring[:1])) % 2 for ring in rings)
    return [(x0, y0, x1, y1) for x0, x1 in zip(xs, xs[1:]) for y0, y1 in zip(ys, ys[1:])
            if covers(left, (x0 + x1) / 2, (y0 + y1) / 2) != covers(right, (x0 + x1) / 2, (y0 + y1) / 2)]


def same_drawing(timed, checked):
    """Refuse a GDS that draws anything else than the DEF. A pin with several boxes on a layer needs its label only once."""
    kind = lambda key: "boxes" if len(key) == 5 else "labels" if isinstance(key[1], tuple) else "vias" if key[0].startswith("VIA_") else "cells"
    only = [[key for key, number in a.items() if b.get(key) != number] for a, b in ((timed, checked), (checked, timed))]
    labelled = {key[:2] for key in checked if kind(key) == "labels"}
    only[0] = [key for key in only[0] if key[:2] not in labelled]
    if only[0] or only[1]:
        raise ValueError(f"the DEF alone has {only[0][:3]}, the GDS alone has {only[1][:3]}")
    count = Counter()
    for key, number in checked.items():
        count[kind(key)] += number
    return dict(count)
