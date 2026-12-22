"""Exact terms for values that depend on the input stream, used by prove_v2.py.

Such a value is one of
  Linear    a whole number: a constant plus coefficient * symbol for some symbols; a register holds it modulo 2^32
  Lanes     four bytes, each a known number or the low eight bits of a symbol
  Function  any function of one Linear, as a node in a graph of machine operations
and a plain int is a 32-bit word that is the same for every input. A symbol stands for an input sample, for RQNT8 of a
Linear, or for the floor of a Linear over 2^32 (the high word of 64-bit arithmetic). Equal definitions get the same symbol,
so two values with the same normal form are equal for every input. An operation without an exact rule raises Unsupported:
nothing is approximated.

Each symbol also has the value it takes for the one stream that really runs, which checks every rule along the way.
"""
from array import array
from functools import reduce
from math import gcd
from operator import or_

import numpy as np

from custom import MASK, execute_custom, signed

SCALE = (1 << 29) - 1                                      # RQNT8 reads these bits of its second operand
UNIT = array("q", [1]).tobytes()
PRODUCTS = ("mul", "mulh", "mulhsu", "mulhu")


class Unsupported(Exception):
    """The proof has no exact rule for this. It says nothing about the image."""


def bounded(low, high):
    return -(1 << 31) <= low and high < 1 << 31


class Linear:
    __slots__ = ("terms", "constant")

    def __init__(self, terms, constant=0):
        self.terms, self.constant = terms, constant

    def plus(self, other, factor=1):
        terms = dict(self.terms)
        for symbol, coefficient in other.terms.items():
            total = terms.get(symbol, 0) + factor * coefficient
            if total:
                terms[symbol] = total
            else:
                terms.pop(symbol, None)
        return Linear(terms, self.constant + factor * other.constant)

    def times(self, factor):
        return Linear({symbol: factor * c for symbol, c in self.terms.items()} if factor else {}, factor * self.constant)

    def key(self):
        symbols = sorted(self.terms)
        try:
            return array("q", symbols).tobytes(), array("q", [self.terms[s] for s in symbols]).tobytes(), self.constant
        except OverflowError:
            raise Unsupported("a coefficient of more than 64 bits") from None


class Lanes:
    __slots__ = ("symbols", "known")

    def __init__(self, symbols, known=0):
        self.symbols, self.known = tuple(symbols), known   # symbol 0: this byte is the one in `known`, else that is 0


class Function:
    __slots__ = ("variable", "node")

    def __init__(self, variable, node):
        self.variable, self.node = variable, node


# ----- operations on arrays of whole numbers; every operand counts modulo 2^32 unless the name says otherwise
def _word(x):
    return x & MASK


def _signed(x):
    return ((x & MASK) ^ (1 << 31)) - (1 << 31)


def _wide(a, b):
    return ((_word(a).astype(np.uint64) * _word(b).astype(np.uint64)) >> np.uint64(32)).astype(np.int64)


def _rqnt8(value, scale):
    product = _signed(value) * (((scale & 0xFFFF) ^ 0x8000) - 0x8000)
    shift = scale >> 16 & 31
    size = np.abs(product)
    size = (size >> shift) + (2 * (size & (1 << shift) - 1) >= 1 << shift)
    return np.clip(np.where(product < 0, -size, size) + (((scale >> 21 & 0xFF) ^ 0x80) - 0x80), -128, 127)


ARRAYS = {"add": lambda a, b: a + b, "sub": lambda a, b: a - b, "sll": lambda a, b: _word(a) << (b & 31),
          "slt": lambda a, b: _signed(a) < _signed(b), "sltu": lambda a, b: _word(a) < _word(b),
          "eq": lambda a, b: _word(a) == _word(b), "xor": lambda a, b: a ^ b, "or": lambda a, b: a | b,
          "and": lambda a, b: a & b, "srl": lambda a, b: _word(a) >> (b & 31), "sra": lambda a, b: _signed(a) >> (b & 31),
          "mul": lambda a, b: _signed(a) * _signed(b), "mulh": lambda a, b: _signed(a) * _signed(b) >> 32,
          "mulhsu": lambda a, b: _signed(a) * _word(b) >> 32, "mulhu": _wide, "rqnt8": _rqnt8,
          "if": lambda p, a, b: np.where(p != 0, a, b)}


def contract(values, multiplier, shift, relu):
    """The rounding rule of the numeric contract (fault-nn/stream_v2.py) for an array of accumulators."""
    scaled = values * multiplier
    size = np.abs(scaled) + (1 << shift - 1) >> shift
    return np.clip(np.where(scaled < 0, -size, size), 0 if relu else -128, 127)


class Terms:
    def __init__(self, roundings=(), reach=0):
        """roundings: (multiplier, shift) pairs that a software requantization may be; reach: largest accumulator."""
        self.known, self.floors = {}, {}                    # definition -> symbol; floor symbol -> its Linear
        self.definition, self.low, self.high, self.value = [None], [0], [0], [0]
        self.numbers = np.zeros((3, 1024), dtype=np.int64)  # low, high and value again, for whole rows of weights
        self.kept = 1                                       # symbols below this one were forgotten
        self.roundings, self.reach = tuple(roundings), reach
        self.variables, self.numbered = [], {}              # (Linear, low, high) of each function variable
        self.nodes, self.node_number, self.factors = [("variable",)], {}, [{1}]
        self.samples, self.matches, self.checked = {}, {}, {}
        self.origin = {}                                    # symbol -> (variable, node) of the function it was found to be

    # ----- symbols
    def symbol(self, definition, low, high, value):
        number = self.known.get(definition)
        if number is None:
            number = self.known[definition] = len(self.low)
            for column, item in zip((self.definition, self.low, self.high, self.value), (definition, low, high, value)):
                column.append(item)
            if number == self.numbers.shape[1]:
                self.numbers = np.concatenate([self.numbers, np.zeros_like(self.numbers)], axis=1)
            self.numbers[:, number] = low, high, value
        return number

    def forget(self, before):
        """Free old definitions. A definition that comes back gets a new number, which can only make a proof fail."""
        for number in range(self.kept, before):
            self.known.pop(self.definition[number], None)
            self.floors.pop(number, None)
            self.definition[number] = None
        self.kept = max(self.kept, before)

    def evaluate(self, term):
        value = self.value
        return term.constant + sum(c * value[s] for s, c in term.terms.items())

    def limits(self, term):
        low = high = term.constant
        for symbol, c in term.terms.items():
            a, b = c * self.low[symbol], c * self.high[symbol]
            low, high = low + min(a, b), high + max(a, b)
        return low, high

    def requantized(self, key, scale, relu):
        """RQNT8 of the linear term with this key, whose values fit 32 bits: a symbol (True, number), or (False, the result)
        if that is the same for every input."""
        scale &= SCALE
        symbols, coefficients, constant = key
        definition = (symbols, coefficients, constant, scale, relu)
        number = self.known.get(definition)
        if number is not None:
            return True, number
        factors = np.frombuffer(coefficients, dtype=np.int64)
        low, high, value = self.numbers[:, np.frombuffer(symbols, dtype=np.int64)]
        up, down = np.maximum(factors, 0), np.minimum(factors, 0)
        totals = int(up @ low + down @ high), int(up @ high + down @ low), int(factors @ value)
        ends = [signed(execute_custom("RQNT8", total + constant & MASK, scale, 0), 8) for total in totals]
        if not relu and min(ends) >= 0:                     # ReLU changes nothing: one symbol for both
            return self.requantized(key, scale, 1)
        *ends, result = (max(end, 0) for end in ends) if relu else ends
        if ends[0] == ends[1]:                              # RQNT8 only rises or only falls with its accumulator
            return False, result
        return True, self.symbol(definition, min(ends), max(ends), result)

    def floor(self, term):
        """floor(term / 2^32) as a Linear."""
        low, high = self.limits(term)
        if low >> 32 == high >> 32:
            return Linear({}, low >> 32)
        number = self.symbol(("floor", *term.key()), low >> 32, high >> 32, self.evaluate(term) >> 32)
        self.floors[number] = term
        return Linear({number: 1})

    def telling(self, a, b, length, count=4096, work=400_000_000):
        """Samples for which two Linear terms differ, or None: many random streams evaluated at once, without the machine.
        `work` limits the multiplications."""
        inputs, stack = {}, [*a.terms, *b.terms]
        while stack:
            number = stack.pop()
            if number in inputs:
                continue
            definition = self.definition[number]
            if definition is None:
                return None
            if definition[0] == "sample":
                inputs[number] = ()
            else:
                inputs[number] = [np.frombuffer(part, dtype=np.int64) for part in definition[len(definition) == 4:][:2]]
                stack += inputs[number][0].tolist()
        count = min(count, work // sum(len(parts[0]) for parts in inputs.values() if parts) + 1)
        order, rng, stream = np.array(sorted(inputs)), np.random.default_rng(0), [0] * length
        values = np.empty((len(order), count), dtype=np.int64)
        for row, number in enumerate(order.tolist()):       # a definition only uses older symbols
            definition = self.definition[number]
            if definition[0] == "sample":
                noise = values[row] = rng.integers(-128, 128, count)
                values[row, 1::4] = np.where(noise[1::4] < 0, -128, 127)
                values[row, 2::4] >>= 4
                values[row, 3::4] *= noise[3::4] % 8 == 0
                continue
            symbols, factors = inputs[number]
            total = factors @ values[np.searchsorted(order, symbols)]
            if definition[0] == "floor":
                values[row] = total + definition[3] >> 32
            else:
                *_, constant, scale, relu = definition
                values[row] = np.maximum(ARRAYS["rqnt8"](total + constant, scale), 0 if relu else -128)
        difference = a.plus(b, -1)
        total = np.full(count, difference.constant)
        for symbol, factor in difference.terms.items():
            total += factor * values[np.searchsorted(order, symbol)]
        found = np.flatnonzero(_word(total))
        if not len(found):
            return None
        for row, number in enumerate(order.tolist()):
            if self.definition[number][0] == "sample":
                stream[self.definition[number][1]] = int(values[row, found[0]])
        return stream

    # ----- one machine operation
    def linear(self, x):
        """A word as an exact whole number that equals it modulo 2^32."""
        if type(x) is int:
            return Linear({}, signed(x, 32))
        if type(x) is Lanes:
            if any(self.low[symbol] < 0 for symbol in x.symbols):
                raise Unsupported("arithmetic on packed signed bytes")
            total = Linear({}, x.known)
            for i, symbol in enumerate(x.symbols):
                total = total.plus(Linear({symbol: 1 << 8 * i})) if symbol else total
            return total
        return x

    def lanes(self, x):
        """A word as four bytes if it is a sum of 8-bit symbols that each fill one byte, else unchanged."""
        if type(x) is not Linear or self.bits(x) is None:
            return x
        symbols = [0] * 4
        for symbol, c in x.terms.items():
            place, rest = divmod(c.bit_length() - 1, 8)
            if rest or self.high[symbol] > 127 or x.constant >> 8 * place & 255:
                return x
            symbols[place] = symbol
        return Lanes(symbols, x.constant)

    def byte(self, x):
        """The symbol if the word is one symbol that is a signed byte, else None."""
        if type(x) is Linear and len(x.terms) == 1 and not x.constant:
            (symbol, factor), = x.terms.items()
            if factor == 1 and -128 <= self.low[symbol] and self.high[symbol] <= 127:
                return symbol
        return None

    @staticmethod
    def word(term):
        """A Linear without symbols is a known word."""
        return term if term.terms else term.constant & MASK

    def bits(self, term):
        """Bits that can be set, if every part of the sum is a field of its own; else None."""
        used = term.constant
        if used < 0:
            return None
        for symbol, c in term.terms.items():
            if c <= 0 or c & c - 1 or self.low[symbol] < 0:
                return None
            field = c * ((1 << self.high[symbol].bit_length()) - 1)
            if used & field:
                return None
            used |= field
        return used if used <= MASK else None

    def operate(self, name, x, y):
        """The result of a register operation, exact for every input."""
        if type(x) is int and type(y) is int:
            return int(ARRAYS[name](np.array([x]), np.array([y]))[0]) & MASK
        if type(y) is int and y == 0 and name in ("add", "sub", "or", "xor", "sll", "srl", "sra"):
            return x
        if type(x) is Lanes or type(y) is Lanes:
            result = self.move_bytes(name, x, y)
            if result is not None:
                return result
        if type(x) is not Function and type(y) is not Function:
            a, b = self.linear(x), self.linear(y)
            result = self.exact(name, a, b)
            if result is not None:
                return self.word(result)
            x, y = self.word(a), self.word(b)
        return self.function(name, x, y)

    def move_bytes(self, name, x, y):
        if type(x) is Lanes and type(y) is int:
            step, rest = divmod(y & 31, 8)
            if name == "and" and all(y >> 8 * i & 255 in (0, 255) for i in range(4)):
                return self.packed([s if y >> 8 * i & 255 else 0 for i, s in enumerate(x.symbols)], x.known & y)
            if name == "sll" and not rest:
                return self.packed((0,) * step + x.symbols[:4 - step], x.known << 8 * step & MASK)
            if name == "srl" and not rest:
                return self.packed(x.symbols[step:] + (0,) * step, x.known >> 8 * step)
            if name == "sra" and y & 31 == 24 and x.symbols[3]:
                return Linear({x.symbols[3]: 1})
        return None

    @staticmethod
    def packed(symbols, known):
        return Lanes(symbols, known) if any(symbols) else known

    def exact(self, name, a, b):
        """The rules of linear arithmetic modulo 2^32, or None. A - 2^32 floor(A / 2^32) is the unsigned word of A."""
        if name == "add":
            return a.plus(b)
        if name == "sub":
            return a.plus(b, -1)
        if name == "sltu":
            return self.floor(a).plus(self.floor(b), -1).plus(self.floor(a.plus(b, -1)), -1)
        known = None if b.terms else b.constant & MASK
        if name in ("sll", "sra", "srl"):
            if known is None:
                return None
            shift = known & 31
            if name == "sll" or not shift:
                return a.times(1 << shift)
            low, high = self.limits(a)
            if not bounded(low, high) or name == "srl" and low < 0:
                return None                                 # the register does not hold the number itself
            if not (a.constant | reduce(or_, a.terms.values(), 0)) & (1 << shift) - 1:
                return Linear({symbol: c >> shift for symbol, c in a.terms.items()}, a.constant >> shift)
            return self.floor(a) if shift == 31 else None
        if name == "slt":
            if bounded(*self.limits(a)) and bounded(*self.limits(b)):
                return self.floor(a.plus(b, -1)).times(-1)
            return None
        if name in ("or", "xor"):
            left, right = self.bits(a), self.bits(b)
            return a.plus(b) if left is not None and right is not None and not left & right else None
        if name == "and":
            for mask, term in ((known, a), (None if a.terms else a.constant & MASK, b)):
                used = self.bits(term)
                if mask is not None and used is not None and used & ~mask == 0:
                    return term
            return None
        if name == "rqnt8" and known is not None and bounded(*self.limits(a)):
            symbolic, number = self.requantized(a.key(), known, 0)
            return Linear({number: 1}) if symbolic else Linear({}, number)
        if name not in PRODUCTS or a.terms and b.terms:
            return None
        if a.terms:
            term, factor, term_signed, factor_signed = a, b.constant, name in ("mulh", "mulhsu"), name == "mulh"
        else:
            term, factor, term_signed, factor_signed = b, a.constant, name == "mulh", name in ("mulh", "mulhsu")
        if name == "mul":
            return term.times(factor)
        factor = factor if factor_signed else factor & MASK
        high = self.floor(term.times(factor))
        if not term_signed:
            return high.plus(self.floor(term), -factor)
        return high if bounded(*self.limits(term)) else None

    # ----- functions of one variable
    def placed(self, name, *operands):
        """An operation on functions of one variable: (variable, node)."""
        operands = [self.linear(x) if type(x) is Lanes else x for x in operands]
        variable = next((x.variable for x in operands if type(x) is Function), None)
        if variable is None:
            variable = self.variable(next(x for x in operands if type(x) is Linear))
        return variable, self.node(name, *(self.expression(x, variable) for x in operands))

    def function(self, name, *operands):
        return self.recognised(*self.placed(name, *operands))

    def either(self, variable, condition, a, b):
        """a where the condition node holds, else b."""
        a, b = (self.expression(self.linear(x) if type(x) is Lanes else x, variable) for x in (a, b))
        return self.recognised(variable, self.node("if", condition, a, b))

    def variable(self, term):
        """The variable behind a term: its symbols and constant divided by their common factor. A rounding that was found
        in a function counts as that function, so that both can be used together."""
        for symbol in term.terms:
            if symbol in self.origin:
                return self.origin[symbol][0]
        while all(symbol in self.floors for symbol in term.terms):
            term = self.floors[next(iter(term.terms))]
        data = {s: c for s, c in term.terms.items() if s not in self.floors}
        common = gcd(term.constant, *data.values())
        base = Linear({s: c // common for s, c in data.items()}, term.constant // common)
        key = base.key()
        if key not in self.numbered:
            self.numbered[key] = len(self.variables)
            self.variables.append((base, *self.limits(base)))
        return self.numbered[key]

    def expression(self, x, variable):
        """The node for an operand as a function of this variable."""
        if type(x) is int:
            return self.node("sum", x)
        if type(x) is Function:
            if x.variable != variable:
                raise Unsupported("an operation on functions of two different sums")
            return x.node
        base, constant = self.variables[variable][0], x.constant
        parts = [(c, self.origin[s][1]) for s, c in sorted(x.terms.items()) if self.origin.get(s, (None,))[0] == variable]
        data = {s: c for s, c in x.terms.items() if s not in self.floors and self.origin.get(s, (None,))[0] != variable}
        if data:
            symbol = next(iter(data))
            factor, rest = divmod(data[symbol], base.terms.get(symbol, 0) or MASK)
            if rest or data != {s: factor * c for s, c in base.terms.items()}:
                raise Unsupported("an operation on two different sums")
            constant -= factor * base.constant
            parts.append((factor, 0))
        parts += [(c, self.node("floor", self.expression(self.floors[s], variable)))
                  for s, c in sorted(x.terms.items()) if s in self.floors]
        return self.node("sum", constant, *parts)

    def node(self, name, *arguments):
        definition = (name, *arguments)
        number = self.node_number.get(definition)
        if number is None:
            if name == "sum" and arguments == (0, (1, 0)):
                return 0
            number = self.node_number[definition] = len(self.nodes)
            self.nodes.append(definition)
            uses = arguments[1:] if name == "sum" else [(1, part) for part in arguments]
            self.factors.append(set().union(*({factor} if part == 0 else self.factors[part] for factor, part in uses)))
        return number

    def table(self, node, points, done=None):
        """The values of a node at these points of its variable."""
        done = {0: points} if done is None else done
        needed, stack = set(), [node]
        while stack:
            number = stack.pop()
            if number not in done and number not in needed:
                needed.add(number)
                name, *arguments = self.nodes[number]
                stack += [part for _, part in arguments[1:]] if name == "sum" else arguments
        for number in sorted(needed):
            name, *arguments = self.nodes[number]
            if name == "sum":                               # the only node that needs the number itself, not modulo 2^32
                if abs(arguments[0]) + sum(abs(f) * int(np.abs(done[part]).max()) for f, part in arguments[1:]) >= 1 << 62:
                    raise Unsupported("a sum of more than 62 bits")
                value = np.full_like(points, arguments[0])
                for factor, part in arguments[1:]:
                    value = value + factor * done[part]
            elif name == "floor":
                value = done[arguments[0]] >> 32
            else:
                value = np.asarray(ARRAYS[name](*(done[a] for a in arguments)), dtype=np.int64)
            done[number] = value
        return done[node]

    def recognised(self, variable, node):
        """A function that is a requantization of its variable becomes that symbol; others stay functions."""
        base, low, high = self.variables[variable]
        if len(base.terms) == 1 and base.key()[1:] == (UNIT, 0) and high - low < 256:
            points = np.arange(low, high + 1, dtype=np.int64)
            results, definition = _signed(self.table(node, points)), self.definition[next(iter(base.terms))]
            if (results == points).all():
                return base
            if (results == np.maximum(points, 0)).all() and definition is not None and len(definition) == 5:
                *key, scale, _ = definition
                return self.found(variable, node, key, scale, 1)
        if (node, low, high) not in self.matches:
            self.matches[node, low, high] = self.match(node, low, high)
        if not self.matches[node, low, high]:
            return Function(variable, node)
        factor, scale, relu = self.matches[node, low, high]
        return self.found(variable, node, base.times(factor).key(), scale, relu)

    def found(self, variable, node, key, scale, relu):
        symbolic, number = self.requantized(key, scale, relu)
        if not symbolic:
            return number & MASK
        self.origin[number] = variable, node
        return Linear({number: 1})

    def match(self, node, low, high):
        """(factor, scale, relu) if the node is RQNT8 of factor * variable wherever the variable can be, else ()."""
        done = self.samples
        if not done:
            spread = np.random.default_rng(0).integers(-self.reach, self.reach + 1, 400)
            done[0] = np.unique(np.concatenate([spread, spread >> 4, spread >> 8, np.arange(-200, 201)])).astype(np.int64)
        sampled = _signed(self.table(node, done[0], done))
        inside = (done[0] >= low) & (done[0] <= high)
        for multiplier, shift in self.roundings:
            factors = {f for f in self.factors[node] if f > 0}
            factors |= {f // multiplier for f in factors if f % multiplier == 0}
            for factor in sorted(f for f in factors if f * max(-low, high) <= self.reach):
                for relu in (1, 0):
                    if (sampled == contract(done[0] * factor, multiplier, shift, relu))[inside].all():
                        if self.everywhere(low, high + 1, node, factor, multiplier, shift, relu):
                            return factor, multiplier & 0xFFFF | shift << 16, relu
        return ()

    def everywhere(self, start, stop, node, *rounding, chunk=1 << 18):
        """Is the node this rounding for every start <= variable < stop? Parts that were compared before are not repeated."""
        factor, multiplier, shift, relu = rounding
        done, at = self.checked.setdefault((node, *rounding), []), start
        for first, last in sorted(done) + [(stop, stop)]:
            for low in range(at, min(first, stop), chunk):
                points = np.arange(low, min(low + chunk, first, stop), dtype=np.int64)
                if (_signed(self.table(node, points)) != contract(points * factor, multiplier, shift, relu)).any():
                    return False
            at = max(at, last)
        apart = [part for part in done if part[1] < start or part[0] > stop]
        touching = [part for part in done if part not in apart] + [(start, stop)]
        done[:] = [*apart, (min(first for first, _ in touching), max(last for _, last in touching))]
        return True
