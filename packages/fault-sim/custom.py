"""Integer semantics for the twelve Fault-V 1.0 custom instructions."""

MASK = (1 << 32) - 1


def signed(value, bits):
    return (value & ((1 << bits) - 1)) - ((value >> (bits - 1) & 1) << bits)


def dot4(a, b):
    return sum(signed(a >> offset, 8) * signed(b >> offset, 8) for offset in range(0, 32, 8))


def limit(value, bits):
    bound = 1 << (bits - 1)
    return min(bound - 1, max(-bound, value))


def lanes(word, width, count):
    return [signed(word >> (width * i), width) for i in range(count)]


def dot(a, b):
    return sum(x * y for x, y in zip(a, b))


def execute_custom(name, a, b, old_rd):
    if not all(type(x) is int and 0 <= x <= MASK for x in (a, b, old_rd)):
        raise ValueError("expected three unsigned 32-bit register words")
    if name == "DOT4":
        value = dot4(a, b)
    elif name == "DOT4ACC":
        value = dot4(a, b) + old_rd
    elif name in ("MUL16", "MAC16"):
        value = signed(a, 16) * signed(b, 16) + (old_rd if name == "MAC16" else 0)
    elif name == "ADDSAT":
        value = limit(signed(a, 32) + signed(b, 32), 32)
    elif name == "QNT8":
        value = limit(signed(a, 32) >> (b & 31), 8)
    elif name in ("ADD8SAT", "SUB8SAT"):
        polarity = 1 if name == "ADD8SAT" else -1
        value = sum((limit(x + polarity*y, 8) & 255) << (8*i)
                    for i, (x, y) in enumerate(zip(lanes(a, 8, 4), lanes(b, 8, 4))))
    elif name == "RQNT8":
        product = signed(a, 32) * signed(b, 16)
        divisor = 1 << ((b >> 16) & 31)
        quotient, remainder = divmod(abs(product), divisor)
        magnitude = quotient + int(2 * remainder >= divisor)
        rounded = -magnitude if product < 0 else magnitude
        value = limit(rounded + signed(b >> 21, 8), 8)
    elif name == "DOT2SAT":
        value = limit(dot(lanes(a, 16, 2), lanes(b, 16, 2)), 32)
    elif name == "DOT8":
        value = dot(lanes(a, 4, 8), lanes(b, 4, 8))
    elif name == "DOT4SU":
        value = dot(lanes(a, 8, 4), [(b >> offset) & 255 for offset in range(0, 32, 8)])
    else:
        raise ValueError(f"UNSUPPORTED_OP: {name}")
    return value & MASK
