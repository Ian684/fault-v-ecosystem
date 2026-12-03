"""Partial v1 instruction interpreter for the first RTL differential test."""

MASK = (1 << 32) - 1


def signed(value, bits):
    return (value & ((1 << bits) - 1)) - ((value >> (bits - 1) & 1) << bits)


def dot4(a, b):
    return sum(signed(a >> offset, 8) * signed(b >> offset, 8) for offset in range(0, 32, 8))


def run(words, bus=None):
    registers = [0] * 32
    commits = []
    pc = 0
    for _ in range(4096):
        if pc & 3 or pc >= len(words) * 4:
            raise ValueError(f"invalid CPU smoke fetch at {pc:08x}")
        word = words[pc // 4]
        next_pc = pc + 4
        rd = (word >> 7) & 31
        rs1 = (word >> 15) & 31
        rs2 = (word >> 20) & 31
        opcode = word & 127
        funct3 = (word >> 12) & 7
        funct7 = word >> 25
        if word in (0x73, 0x100073):
            return commits, (8 if word == 0x73 else 9, pc, 0)
        if opcode == 0x63 and funct3 in (0, 1, 4, 5, 6, 7):
            left, right = registers[rs1], registers[rs2]
            tests = {0: left == right, 1: left != right, 4: signed(left, 32) < signed(right, 32),
                     5: signed(left, 32) >= signed(right, 32), 6: left < right, 7: left >= right}
            if tests[funct3]:
                offset = ((word >> 31) << 12) | ((word >> 7 & 1) << 11)
                offset |= ((word >> 25 & 63) << 5) | ((word >> 8 & 15) << 1)
                next_pc = pc + signed(offset, 13)
            rd, value = 0, 0
        elif opcode == 0x03 and funct3 == 2 and bus is not None:
            value = bus.read((registers[rs1] + signed(word >> 20, 12)) & MASK)
        elif opcode == 0x23 and funct3 == 2 and bus is not None:
            offset = (word >> 25 << 5) | rd
            bus.write((registers[rs1] + signed(offset, 12)) & MASK, registers[rs2])
            rd, value = 0, 0
        elif opcode == 0x6f:
            offset = ((word >> 31) << 20) | ((word >> 12 & 255) << 12)
            offset |= ((word >> 20 & 1) << 11) | ((word >> 21 & 1023) << 1)
            value, next_pc = pc + 4, (pc + signed(offset, 21)) & MASK
        elif opcode == 0x67 and funct3 == 0:
            value = pc + 4
            next_pc = ((registers[rs1] + signed(word >> 20, 12)) & MASK) & ~1
        elif opcode == 0x37:
            value = word & 0xfffff000
        elif opcode == 0x17:
            value = pc + (word & 0xfffff000)
        elif opcode == 0x13 and funct3 in (0, 4, 6, 7):
            left, immediate = registers[rs1], signed(word >> 20, 12)
            value = {0: left + immediate, 4: left ^ immediate,
                     6: left | immediate, 7: left & immediate}[funct3]
        elif opcode == 0x13 and funct3 == 1 and funct7 == 0:
            value = registers[rs1] << rs2
        elif opcode == 0x33 and funct3 == 0 and funct7 in (0, 32):
            value = registers[rs1] + (-1 if funct7 else 1) * registers[rs2]
        elif opcode == 0x0b and funct3 == 0 and funct7 in (0, 1):
            value = dot4(registers[rs1], registers[rs2]) + (registers[rd] if funct7 else 0)
        else:
            raise ValueError(f"UNSUPPORTED_OP: {word:08x} at {pc:08x}")
        value &= MASK
        if rd:
            registers[rd] = value
        commits.append((pc, word, rd, value if rd else 0, int(bool(rd))))
        pc = next_pc & MASK
    raise ValueError("CPU smoke exceeded instruction budget")
