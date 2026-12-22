"""Narrow, validated FW package for the word-aligned Fault-V v1 ASIC image."""
import json
import re
from struct import Struct

ELF_HEADER = Struct("<16sHHIIIIIHHHHHH")
PROGRAM_HEADER = Struct("<8I")
SECTION_HEADER = Struct("<10I")
SYMBOL = Struct("<IIIBBH")
MAX_ELF = 1 << 20
MAX_PACKAGE = 1 << 17
STACK_RESERVE = 1024
FORMAT = "fault-v-fvp/1"
SECTIONS = {".text": (1, 6, "IMEM"), ".data": (1, 3, "DMEM"), ".bss": (8, 3, "DMEM")}


def read_bounded(path, limit):
    with path.open("rb") as file:
        content = file.read(limit + 1)
    if len(content) > limit:
        raise ValueError(f"file exceeds {limit} bytes")
    return content


def checked_slice(raw, offset, size):
    if offset + size > len(raw):        # both come from unsigned fields
        raise ValueError("ELF object extends past file bounds")
    return raw[offset:offset + size]


def entries(raw, offset, count, layout, entry_size):
    if not 1 <= count <= 256 or entry_size != layout.size or offset < ELF_HEADER.size:
        raise ValueError("invalid ELF header table")
    return list(layout.iter_unpack(checked_slice(raw, offset, count * entry_size)))


def parse_elf(raw):
    if not ELF_HEADER.size <= len(raw) <= MAX_ELF:
        raise ValueError("ELF size outside bounds")
    ident, kind, arch, version, entry, phoff, shoff, flags, ehsize, phsize, phnum, shsize, shnum, shstr = ELF_HEADER.unpack_from(raw)
    if (ident[:7] != b"\x7fELF\x01\x01\x01" or ident[7:] != bytes(9) or kind != 2 or arch != 243
            or version != 1 or flags != 0 or ehsize != ELF_HEADER.size):
        raise ValueError("expected little-endian static ELF32 RISC-V, soft-float, no RVC")
    program = entries(raw, phoff, phnum, PROGRAM_HEADER, phsize)
    sections = entries(raw, shoff, shnum, SECTION_HEADER, shsize)
    if not 0 < shstr < len(sections) or sections[shstr][1] != 3:
        raise ValueError("invalid ELF section-name table")
    names = checked_slice(raw, sections[shstr][4], sections[shstr][5])

    allocated = {}
    read_only_data = False
    symbols = 0
    for name_index, type_, bits, addr, offset, size, link, _, align, elsize in sections:
        end = names.find(b"\0", name_index)
        if end < 0:
            raise ValueError("invalid ELF section name")
        name = names[name_index:end].decode("ascii")
        if type_ in (4, 6, 9, 11):
            raise ValueError(f"unresolved relocations or dynamic linking in {name}")
        data = b"" if type_ == 8 or size == 0 else checked_slice(raw, offset, size)
        if type_ == 2:
            if (elsize != SYMBOL.size or not data or len(data) % SYMBOL.size or not 0 < link < len(sections)
                    or sections[link][1] != 3):
                raise ValueError("invalid ELF symbol table")
            for index, symbol in enumerate(SYMBOL.iter_unpack(data)):
                if index and symbol[-1] == 0:
                    raise ValueError("undefined ELF symbol")
            symbols += 1
        if not bits & 2 or size == 0:
            continue
        constant_data = name == ".data" and (type_, bits) == (1, 2)
        aligned = align == 4 or (name == ".bss" and align in (8, 16) and addr % align == 0)
        if (name in allocated or name not in SECTIONS
                or (not constant_data and SECTIONS[name][:2] != (type_, bits))
                or not aligned or (addr | size) & 3):
            raise ValueError(f"unsupported allocated ELF section: {name}")
        read_only_data |= constant_data
        allocated[name] = (addr, offset, size, data)
    if symbols != 1 or ".text" not in allocated:
        raise ValueError("ELF requires .text and one static symbol table")
    if (".data" in allocated and ".bss" in allocated and
            allocated[".data"][0] + allocated[".data"][2] != allocated[".bss"][0]):
        raise ValueError("data and BSS must be adjacent")

    used = set()
    for type_, offset, vaddr, paddr, size, memsize, bits, align in program:
        if type_ in (0, 0x70000003, 0x6474e551):
            continue
        # GNU ld may emit an empty RW PHDR for the shared linker script.
        if (type_ == 1 and size == memsize == 0 and bits == 6 and vaddr == paddr
                and vaddr % 4 == 0 and ".data" not in allocated and ".bss" not in allocated):
            checked_slice(raw, offset, 0)
            continue
        if (type_ != 1 or vaddr != paddr or not 0 < memsize <= 16384 or size > memsize
                or (vaddr | size | memsize) & 3 or not 4 <= align <= 65536
                or align & (align - 1) or (vaddr - offset) % align):
            raise ValueError("unsupported ELF program header")
        checked_slice(raw, offset, size)
        if bits == 5:
            candidates = [".text"]
        elif bits == 6:
            candidates = [key for key in (".data", ".bss") if key in allocated]
        elif bits == 4 and read_only_data and ".bss" not in allocated:
            candidates = [".data"]
        else:
            raise ValueError("unsupported ELF segment permissions")
        if not candidates or used.intersection(candidates):
            raise ValueError("ELF segment overlap or empty mapping")
        cursor = vaddr
        file_size = 0
        for key in candidates:
            address, start, length, data = allocated[key]
            if cursor != address or (data and offset + file_size != start):
                raise ValueError("ELF segment and section mapping disagree")
            cursor += length
            file_size += len(data)
        if cursor != vaddr + memsize or file_size != size:
            raise ValueError("ELF segment and section sizes disagree")
        used.update(candidates)
    if used != allocated.keys():
        raise ValueError("allocated section is missing its PT_LOAD segment")
    return entry, allocated


def supported(word):
    op, f3, f7 = word & 127, (word >> 12) & 7, word >> 25
    if op in (0x17, 0x37, 0x6f):
        return True
    if op == 0x67:
        return f3 == 0
    if op == 0x63:
        return f3 in (0, 1, 4, 5, 6, 7)
    if op == 0x03:
        return f3 in (0, 1, 2, 4, 5)
    if op == 0x23:
        return f3 in (0, 1, 2)
    if op == 0x0f:
        return f3 == 0
    if op == 0x73:
        return word in (0x73, 0x00100073)
    if op == 0x13:
        return f3 not in (1, 5) or f7 == 0 or (f3 == 5 and f7 == 32)
    if op == 0x33:
        return f7 == 0 or (f7 == 32 and f3 in (0, 5))
    return op == 0x0b and (f7 == 1 or (f7 == 0 and f3 < 4))


def identity(profile, lock):
    if profile["id"] != "fv1-asic-core":
        raise ValueError("UNSUPPORTED_TARGET: firmware requires ASIC UART profile")
    return {"target": profile["id"], "contract_sha256": lock["contract_sha256"],
            "hardware_commit": profile["hardware_commit"], "abi_version": lock["abi_version"]}


def pack(raw, profile, lock):
    from fv import sha
    entry, allocated = parse_elf(raw)
    items = []
    for name, (addr, _, length, data) in sorted(allocated.items()):
        items.append({"name": name, "address": addr, "size": length, "data_hex": data.hex(), "sha256": sha(data)})
    payload = {"format": FORMAT, **identity(profile, lock), "entry": entry,
               "elf_sha256": sha(raw), "startup": "firmware-initializes-dmem",
               "output": "asic-uart-and-status", "segments": items}
    raw_payload = (json.dumps(payload, sort_keys=True, separators=(",", ":")) + "\n").encode("ascii")
    inspect(raw_payload, profile, lock)
    return raw_payload


def inspect(raw, profile, lock):
    from fv import read_json, sha
    if len(raw) > MAX_PACKAGE:
        raise ValueError("firmware package exceeds size limit")
    document = read_json(raw)
    required = {"format": FORMAT, **identity(profile, lock), "entry": profile["isa"]["reset_pc"],
                "startup": "firmware-initializes-dmem", "output": "asic-uart-and-status"}
    if (not isinstance(document, dict) or set(document) != set(required) | {"elf_sha256", "segments"}
            or any(type(document[k]) is not type(v) or document[k] != v for k, v in required.items())):
        raise ValueError("firmware manifest ABI or identity mismatch")
    if not isinstance(document["elf_sha256"], str) or not re.fullmatch("[0-9a-f]{64}", document["elf_sha256"]):
        raise ValueError("invalid ELF identity")
    regions = {r["name"]: (r["base"], r["base"] + r["size"]) for r in profile["memory_map"]}
    if not isinstance(document["segments"], list) or not 1 <= len(document["segments"]) <= 3:
        raise ValueError("invalid firmware segments")
    ranges = {}
    rom = None
    for item in document["segments"]:
        if not isinstance(item, dict) or set(item) != {"name", "address", "size", "data_hex", "sha256"}:
            raise ValueError("malformed firmware segment")
        name, addr, size, encoded = (item[key] for key in ("name", "address", "size", "data_hex"))
        if (not isinstance(name, str) or name not in SECTIONS or name in ranges or type(addr) is not int
                or type(size) is not int or not 0 < size <= 16384 or (addr | size) & 3):
            raise ValueError("invalid firmware address or length")
        region = SECTIONS[name][2]
        lo, hi = regions[region]
        hi -= STACK_RESERVE if region == "DMEM" else 0
        if not lo <= addr < addr + size <= hi:
            raise ValueError(f"segment outside {region} budget: {name}")
        if not isinstance(encoded, str) or not re.fullmatch("[0-9a-f]*", encoded):
            raise ValueError("non-canonical firmware payload")
        data = bytes.fromhex(encoded)
        if len(data) != (0 if name == ".bss" else size) or sha(data) != item["sha256"]:
            raise ValueError(f"firmware payload integrity mismatch: {name}")
        if name == ".text":
            if addr != document["entry"]:
                raise ValueError("ROM must start at ASIC reset entry")
            for offset in range(0, size, 4):
                if not supported(int.from_bytes(data[offset:offset+4], "little")):
                    raise ValueError(f"unsupported instruction at ROM offset 0x{offset:x}")
            rom = data
        ranges[name] = (addr, addr + size)
    if rom is None or (".data" in ranges and ".bss" in ranges and ranges[".data"][1] != ranges[".bss"][0]):
        raise ValueError("missing ROM or nonadjacent data and BSS")
    return document, rom
