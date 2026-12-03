"""Deterministic Fault-V v1 CPU vectors with exact encodings and boundary cases."""

EBREAK = 0x00100073
ECALL = 0x00000073
RAM = 0x10000000
INITIAL = (0x80ff7f01, 0x12345678, 0xaaaaaaaa, 0x00000000)
MASK = 0xffffffff


def imm(op, rd, funct, rs1, value):
    return ((value & 4095) << 20) | (rs1 << 15) | (funct << 12) | (rd << 7) | op


def reg(op, rd, funct, rs1, rs2, f7=0):
    return (f7 << 25) | (rs2 << 20) | (rs1 << 15) | (funct << 12) | (rd << 7) | op


def store(funct, base, source, offset):
    bits = offset & 4095
    return ((bits >> 5) << 25) | (source << 20) | (base << 15) | (funct << 12) | ((bits & 31) << 7) | 0x23


def branch(funct, a, b, offset):
    bits = offset & 0x1fff
    return ((bits >> 12) << 31) | ((bits >> 5 & 63) << 25) | (b << 20) | (a << 15) | (
        funct << 12) | ((bits >> 1 & 15) << 8) | ((bits >> 11 & 1) << 7) | 0x63


def jump(rd, offset):
    bits = offset & 0x1fffff
    return ((bits >> 20) << 31) | ((bits >> 1 & 1023) << 21) | ((bits >> 11 & 1) << 20) | (
        (bits >> 12 & 255) << 12) | (rd << 7) | 0x6f


def load_value(rd, value):
    return [((value + 0x800) & 0xfffff000) | (rd << 7) | 0x37, imm(0x13, rd, 0, rd, value)]


def cases():
    # Explicit edge distributions exercise sign, carry, shift masking and x0.
    pairs = ((0, 0), (-1, 1), (0x80000000, 31), (0x7fffffff, 32),
             (0x80000000, -1), (0x55555555, 0xaaaaaaaa))
    r_ops = (("add", 0, 0), ("sub", 0, 32), ("sll", 1, 0), ("slt", 2, 0), ("sltu", 3, 0),
             ("xor", 4, 0), ("srl", 5, 0), ("sra", 5, 32), ("or", 6, 0), ("and", 7, 0))
    for name, f3, f7 in r_ops:
        for index, (a, b) in enumerate(pairs):
            yield f"{name}-{index}", [*load_value(1, a), *load_value(2, b),
                                       reg(0x33, 3, f3, 1, 2, f7), EBREAK]
    i_ops = (("addi", 0), ("slti", 2), ("sltiu", 3), ("xori", 4), ("ori", 6), ("andi", 7))
    for name, f3 in i_ops:
        for immediate in (-2048, -1, 0, 2047):
            yield f"{name}-{immediate}", [*load_value(1, 0x80000000), imm(0x13, 3, f3, 1, immediate), EBREAK]
    for f3, f7, name in ((1, 0, "slli"), (5, 0, "srli"), (5, 32, "srai")):
        for shift in (0, 1, 31):
            yield f"{name}-{shift}", [*load_value(1, 0x80000001), imm(0x13, 3, f3, 1, f7 * 32 + shift), EBREAK]
    for f3, name in ((0, "beq"), (1, "bne"), (4, "blt"), (5, "bge"), (6, "bltu"), (7, "bgeu")):
        for a, b in ((-1, -1), (-1, 1), (1, -1)):
            yield f"{name}-{a}-{b}", [*load_value(1, a), *load_value(2, b),
                branch(f3, 1, 2, 8), imm(0x13, 3, 0, 0, 5), EBREAK]
    for f3, name, offsets in ((0, "lb", range(4)), (1, "lh", (0, 2)), (2, "lw", (0, 4)),
                               (4, "lbu", range(4)), (5, "lhu", (0, 2))):
        for address in offsets:
            yield f"{name}-{address}", [*load_value(1, RAM), imm(3, 3, f3, 1, address), EBREAK]
    for f3, name, offsets in ((0, "sb", range(4)), (1, "sh", (0, 2)), (2, "sw", (0, 4))):
        for address in offsets:
            yield f"{name}-{address}", [*load_value(1, RAM), *load_value(2, 0x87654321),
                                       store(f3, 1, 2, address), imm(3, 3, 2, 1, address & ~3), EBREAK]
    for index in range(12):
        for id_, rd in (("distinct", 3), ("alias-rs1", 1), ("x0", 0)):
            yield f"custom-{index}-{id_}", [*load_value(1, 0x80ff7f01), *load_value(2, 0x001180ff),
                *load_value(3, 0x7ffffffe), reg(0x0b, rd, index % 4 if index < 4 else index - 4, 1, 2, int(index >= 4)),
                imm(0x13, 4, 0, 0, 0), EBREAK]
    yield "x0-write", [imm(0x13, 0, 0, 0, 123), imm(0x13, 3, 0, 0, -1), EBREAK]
    yield "auipc", [0x00000013, 0xfffff197, EBREAK]
    yield "jal", [jump(3, 8), ECALL, EBREAK]
    yield "jalr-lsb-cleared", [imm(0x13, 1, 0, 0, 13), imm(0x67, 3, 0, 1, 0), ECALL, EBREAK]
    yield "branch-backward", [imm(0x13, 1, 0, 0, 3), imm(0x13, 1, 0, 1, -1),
                              branch(1, 1, 0, -4), EBREAK]
    yield "not-taken-misaligned-branch", [branch(1, 0, 0, 2), EBREAK]
    yield "fence", [0x0ff0000f, EBREAK]
    for name, program in {
        "jal-misaligned": [jump(3, 2)], "jalr-misaligned": [imm(0x67, 3, 0, 0, 3)],
        "taken-misaligned-branch": [branch(0, 0, 0, 2)], "fetch-access": [jump(1, 12), EBREAK],
        "lh-misaligned": [*load_value(1, RAM), imm(3, 3, 1, 1, 1)],
        "sw-misaligned": [*load_value(1, RAM), store(2, 1, 0, 2)],
        "lw-access": [*load_value(1, RAM), imm(3, 3, 2, 1, 16)],
        "sw-access": [*load_value(1, RAM), store(2, 1, 0, 16)],
        "mmio-narrow-load": [*load_value(1, 0x20000000), imm(3, 3, 0, 1, 0)],
        "mmio-narrow-store": [*load_value(1, 0x20000000), store(1, 1, 0, 0)],
        "reserved-op": [0xffffffff], "fence-i-unsupported": [0x0000100f],
        "mul-unsupported": [reg(0x33, 3, 0, 1, 2, 1)], "ecall": [ECALL], "ebreak": [EBREAK],
        "slli-reserved": [imm(0x13, 3, 1, 1, 0x400)], "malformed-system": [0x000000f3],
        "custom-reserved": [reg(0x0b, 3, 4, 1, 2, 0)],
    }.items():
        yield name, program
