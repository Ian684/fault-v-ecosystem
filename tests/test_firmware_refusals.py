"""Every refusal of the firmware package checker, one changed field at a time, on an ELF made by hand."""
import json
import struct
import tempfile
import unittest
from pathlib import Path

from fv import ROOT, load_profile, sha
from isa_cases import EBREAK
from run_sdk_smoke import module_at

FW = module_at("firmware_refusals", ROOT / "packages/fault-sdk/firmware.py")
CORE = module_at("firmware_core", ROOT / "packages/fault-sim/core.py")
PROFILE, LOCK = load_profile("fv1-asic-core")
RAM, NOP = 0x10000000, 0x13
CODE, DATA = struct.pack("<2I", NOP, EBREAK), b"data"
CODE_LOAD, DATA_LOAD = 0, 1                                                             # program headers


class Elf:
    """.text at 0, .data at the start of DMEM and .bss behind it. A test changes fields, then calls bytes()."""

    def __init__(self, data=True, bss=True):
        self.head = dict(ident=b"\x7fELF\x01\x01\x01" + bytes(9), kind=2, arch=243, version=1, entry=0, phoff=52, shoff=0, flags=0,
                         ehsize=52, phsize=32, phnum=None, shsize=40, shnum=None, shstr=None)
        self.contents, self.sections = bytearray(), {}
        self.add("", 0, 0, 0, b"", 0, 0)
        self.add(".text", 1, 6, 0, CODE)
        self.program = [self.load(".text", 5)]
        if data:
            self.add(".data", 1, 3, RAM, DATA)
        if bss:
            self.add(".bss", 8, 3, RAM + 4 * data, 8)
        if data or bss:
            self.program.append(self.load(".data" if data else ".bss", 6, 4 * data, 4 * data + 8 * bss))
        self.add(".strtab", 3, 0, 0, b"\0main\0")
        self.add(".symtab", 2, 0, 0, bytes(16) + struct.pack("<IIIBBH", 1, 0, 8, 18, 0, 1), elsize=16)

    def add(self, name, type_, bits, addr, data, align=4, elsize=0):
        """data: the bytes in the file, or for .bss the size."""
        size = data if type_ == 8 else len(data)
        self.sections[name] = dict(type=type_, bits=bits, addr=addr, offset=256 + len(self.contents), size=size, link=None, info=0,
                                   align=align, elsize=elsize)
        if type_ != 8:
            self.contents += data + bytes(-len(data) % 4)
        return self

    def load(self, name, bits, size=None, memsize=None):
        section = self.sections[name]
        size = section["size"] if size is None else size
        return dict(type=1, offset=section["offset"], vaddr=section["addr"], paddr=section["addr"], size=size,
                    memsize=size if memsize is None else memsize, bits=bits, align=4)

    def bytes(self, name_end=b"\0"):
        sections = {**self.sections, ".shstrtab": dict(type=3, bits=0, addr=0, offset=0, size=0, link=0, info=0, align=1, elsize=0)}
        names, table = b"", b""
        order = list(sections)
        for name in order:                                  # "a.data" is a second section with the name .data
            text = name.lstrip("a").encode() + (name_end if name == order[-1] else b"\0")
            sections[name] = {"name": len(names), **sections[name]}
            names += text
        last = sections[order[-1]]
        last.update(offset=256 + len(self.contents), size=len(names))
        for section in sections.values():
            if section["link"] is None:
                section["link"] = order.index(".strtab")
        contents = bytes(self.contents) + names + bytes(-len(names) % 4)
        for section in sections.values():
            table += FW.SECTION_HEADER.pack(*section.values())
        program = b"".join(FW.PROGRAM_HEADER.pack(*row.values()) for row in self.program)
        filled = dict(shoff=256 + len(contents), phnum=len(self.program), shnum=len(sections), shstr=len(sections) - 1)
        head = {key: filled.get(key) if value in (None, 0) and key in filled else value for key, value in self.head.items()}
        return (FW.ELF_HEADER.pack(*head.values()) + program).ljust(256, b"\0") + contents + table


class ElfTests(unittest.TestCase):
    def accept(self, elf, names=(".bss", ".data", ".text")):
        entry, allocated = FW.parse_elf(elf if isinstance(elf, bytes) else elf.bytes())
        self.assertEqual((entry, tuple(sorted(allocated))), (0, names))
        return allocated

    def refuse(self, elf, message):
        with self.assertRaisesRegex(ValueError, message):
            FW.parse_elf(elf if isinstance(elf, bytes) else elf.bytes())

    def changed(self, where, options=None, **fields):
        elf = Elf(**(options or {}))
        (elf.head if where == "head" else elf.sections[where] if isinstance(where, str) else elf.program[where]).update(fields)
        return elf

    def test_the_unchanged_file(self):
        allocated = self.accept(Elf())
        self.assertEqual([allocated[name][::3] for name in (".text", ".data", ".bss")], [(0, CODE), (RAM, DATA), (RAM + 4, b"")])
        self.accept(Elf(data=False), (".bss", ".text"))
        self.accept(Elf(bss=False), (".data", ".text"))
        self.accept(Elf(data=False, bss=False), (".text",))
        FW.inspect(FW.pack(Elf().bytes(), PROFILE, LOCK), PROFILE, LOCK)

    def test_header(self):
        good = b"\x7fELF\x01\x01\x01" + bytes(9)
        for index in range(16):
            ident = good[:index] + bytes([good[index] ^ 1]) + good[index + 1:]
            self.refuse(self.changed("head", ident=ident), "expected little-endian static ELF32")
        for field, values in dict(kind=(1, 3), arch=(3,), version=(0, 2), flags=(1, 4), ehsize=(0, 64)).items():
            for value in values:
                with self.subTest(field=field, value=value):
                    self.refuse(self.changed("head", **{field: value}), "expected little-endian static ELF32")

    def test_size(self):
        raw = Elf().bytes()
        self.refuse(raw[:51], "size outside bounds")
        self.accept(raw + bytes(FW.MAX_ELF - len(raw)))
        self.refuse(raw + bytes(FW.MAX_ELF - len(raw) + 1), "size outside bounds")

    def test_tables(self):
        for fields in (dict(phoff=48), dict(phoff=1), dict(shoff=51), dict(phnum=257), dict(shnum=257), dict(phsize=40), dict(shsize=32)):
            with self.subTest(fields):
                self.refuse(self.changed("head", **fields), "invalid ELF header table")
        empty = Elf()
        empty.program = []
        self.refuse(empty, "invalid ELF header table")
        for fields in (dict(phoff=1 << 20), dict(shoff=0xFFFFFFFC), dict(phnum=256)):
            with self.subTest(fields):
                self.refuse(self.changed("head", **fields), "past file bounds")

    def test_names(self):
        for index in (1, 7, 100):                                                       # .text, one behind the last, far outside
            self.refuse(self.changed("head", shstr=index), "invalid ELF section-name table")
        raw = bytearray(Elf().bytes())
        raw[50:52] = bytes(2)
        self.refuse(bytes(raw), "invalid ELF section-name table")
        raw = Elf().bytes(name_end=b"")                                                 # the last name has no end
        self.refuse(raw, "invalid ELF section name$")

    def test_only_static_files(self):
        for type_ in (4, 6, 9, 11):
            self.refuse(Elf().add(".x", type_, 0, 0, b"1234"), "unresolved relocations or dynamic linking in .x")
        self.accept(Elf().add(".comment", 1, 0, 0, b"1234"))

    def test_symbols(self):
        for fields in (dict(elsize=24), dict(size=0), dict(size=24), dict(link=0), dict(link=9), dict(link=1)):
            with self.subTest(fields):
                self.refuse(self.changed(".symtab", **fields), "invalid ELF symbol table")
        elf = Elf()
        at = elf.sections[".symtab"]["offset"] - 256 + 16 + 14
        elf.contents[at:at + 2] = bytes(2)
        self.refuse(elf, "undefined ELF symbol")
        self.refuse(Elf().add("a.symtab", 2, 0, 0, bytes(16), elsize=16), "one static symbol table")
        none = Elf()
        none.sections[".symtab"]["type"] = 1
        self.refuse(none, "one static symbol table")

    def test_sections(self):
        empty = dict(type=1, bits=2, size=0, offset=0xFFFFFFF0)                         # nothing to load: its offset does not matter
        for name in (".rodata", ".data"):
            elf = Elf(data=False).add(name, 1, 2, 5, b"")
            elf.sections[name].update(empty)
            self.accept(elf, (".bss", ".text"))
        self.refuse(self.changed(".data", size=1 << 20), "past file bounds")
        self.refuse(Elf(data=False).add(".rodata", 1, 2, RAM, DATA), "unsupported allocated ELF section: .rodata")
        self.refuse(Elf().add("a.data", 1, 3, RAM + 64, DATA), "unsupported allocated ELF section: .data")
        for name, fields in ((".text", dict(bits=2)), (".text", dict(bits=7)), (".data", dict(bits=7)), (".data", dict(type=8)),
                             (".bss", dict(type=1)), (".text", dict(align=8)), (".data", dict(align=8)), (".data", dict(align=2)),
                             (".bss", dict(align=32)), (".bss", dict(align=8)), (".data", dict(addr=RAM + 2)), (".data", dict(size=3)),
                             (".bss", dict(size=6))):
            with self.subTest(name=name, **fields):
                self.refuse(self.changed(name, **fields), f"unsupported allocated ELF section: {name}")
        for align in (8, 16):
            self.accept(self.changed(".bss", dict(data=False), align=align), (".bss", ".text"))
        self.refuse(self.changed(".bss", dict(data=False), align=32), "unsupported allocated ELF section: .bss")
        elf = Elf()
        elf.sections[".text"]["bits"] = 0
        self.refuse(elf, "requires .text")
        self.refuse(self.changed(".bss", addr=RAM + 8), "data and BSS must be adjacent")

    def test_program_headers_that_load_nothing(self):
        junk = dict(offset=0xFFFFFFF0, vaddr=1, paddr=2, size=3, memsize=1, bits=7, align=3)
        for type_ in (0, 0x70000003, 0x6474E551):
            elf = Elf()
            elf.program.append(dict(type=type_, **junk))
            self.accept(elf)
        self.refuse(self.changed(CODE_LOAD, type=2), "unsupported ELF program header")

        def empty(options, **fields):
            elf = Elf(**options)
            elf.program.append(dict(type=1, offset=0, vaddr=RAM, paddr=RAM, size=0, memsize=0, bits=6, align=4) | fields)
            return elf
        code_only = dict(data=False, bss=False)
        self.accept(empty(code_only), (".text",))
        self.refuse(empty(code_only, offset=1 << 20), "past file bounds")
        for fields in (dict(type=2), dict(size=4), dict(bits=4), dict(paddr=0), dict(vaddr=RAM + 2, paddr=RAM + 2)):
            with self.subTest(fields):
                self.refuse(empty(code_only, **fields), "unsupported ELF program header")
        for options in (dict(data=False), dict(bss=False)):
            self.refuse(empty(options), "unsupported ELF program header")

    def test_program_header_fields(self):
        for fields in (dict(paddr=RAM), dict(memsize=0, size=0), dict(memsize=16388), dict(size=12), dict(size=6), dict(memsize=10),
                       dict(align=2), dict(align=12), dict(align=1 << 17)):
            with self.subTest(fields):
                self.refuse(self.changed(CODE_LOAD, **fields), "unsupported ELF program header")
        elf = Elf()
        elf.program[CODE_LOAD].update(vaddr=2, paddr=2)
        self.refuse(elf, "unsupported ELF program header")
        elf.program[CODE_LOAD].update(vaddr=0, paddr=0, align=4, offset=258)
        self.refuse(elf, "unsupported ELF program header")
        for offset, align, good in ((256, 256, True), (256, 512, False), (264, 8, True), (264, 12, False)):
            elf = self.changed(CODE_LOAD, offset=offset, align=align)                   # 264 is a multiple of 12
            elf.sections[".text"]["offset"] = offset
            self.accept(elf) if good else self.refuse(elf, "unsupported ELF program header")
        self.refuse(self.changed(CODE_LOAD, size=16384, memsize=16384), "past file bounds")

    def test_permissions(self):
        for index, bits in ((CODE_LOAD, 7), (CODE_LOAD, 1), (DATA_LOAD, 7), (DATA_LOAD, 2), (DATA_LOAD, 4)):
            with self.subTest(index=index, bits=bits):
                self.refuse(self.changed(index, bits=bits), "unsupported ELF segment permissions")

        def constant(bits, **options):
            elf = Elf(**options)
            elf.sections[".data"]["bits"] = bits
            elf.program[DATA_LOAD]["bits"] = 4
            return elf
        self.accept(constant(2, bss=False), (".data", ".text"))
        writable = constant(2, bss=False)
        writable.program[DATA_LOAD]["bits"] = 7
        for elf in (constant(3, bss=False), constant(2), writable):
            self.refuse(elf, "unsupported ELF segment permissions")

    def test_segments_match_their_sections(self):
        for bits, options in ((5, {}), (6, dict(data=False, bss=False))):
            elf = Elf(**options)
            elf.program.append(elf.load(".text", bits))
            self.refuse(elf, "overlap or empty mapping")
        self.refuse(self.changed(CODE_LOAD, vaddr=4, paddr=4), "mapping disagree")
        self.refuse(self.changed(DATA_LOAD, offset=256), "mapping disagree")
        self.accept(self.changed(".bss", offset=1))                                     # .bss has no bytes in the file
        for index, fields in ((CODE_LOAD, dict(size=4, memsize=4)), (CODE_LOAD, dict(memsize=12)), (DATA_LOAD, dict(size=0)),
                              (DATA_LOAD, dict(size=8)), (DATA_LOAD, dict(memsize=4))):
            with self.subTest(index=index, **fields):
                self.refuse(self.changed(index, **fields), "sizes disagree")
        for index in (CODE_LOAD, DATA_LOAD):
            elf = Elf()
            del elf.program[index]
            self.refuse(elf, "missing its PT_LOAD segment")


class PackageTests(unittest.TestCase):
    def setUp(self):
        self.document = json.loads(FW.pack(Elf().bytes(), PROFILE, LOCK))
        self.segments = {item["name"]: item for item in self.document["segments"]}

    def inspect(self, document=None):
        return FW.inspect(json.dumps(self.document if document is None else document).encode(), PROFILE, LOCK)

    def refuse(self, message, document=None):
        with self.assertRaisesRegex(ValueError, message):
            self.inspect(document)

    def test_size(self):
        raw = json.dumps(self.document).encode()
        self.assertEqual(FW.inspect(raw + b" " * (FW.MAX_PACKAGE - len(raw)), PROFILE, LOCK)[1], CODE)
        with self.assertRaisesRegex(ValueError, "exceeds size limit"):
            FW.inspect(raw + b" " * (FW.MAX_PACKAGE - len(raw) + 1), PROFILE, LOCK)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "file"
            path.write_bytes(b"12345")
            self.assertEqual(FW.read_bounded(path, 5), b"12345")
            with self.assertRaisesRegex(ValueError, "exceeds 4 bytes"):
                FW.read_bounded(path, 4)

    def test_identity(self):
        with self.assertRaisesRegex(ValueError, "UNSUPPORTED_TARGET"):
            FW.inspect(json.dumps(self.document).encode(), *load_profile("fv1-fpga-demo"))
        for field in ("format", "target", "contract_sha256", "hardware_commit", "abi_version", "startup", "output"):
            self.refuse("ABI or identity mismatch", {**self.document, field: "other"})
        for entry in (4, False, 0.0):
            self.refuse("ABI or identity mismatch", {**self.document, "entry": entry})

    def test_document(self):
        for document in (list(self.document), "text", 5, {**self.document, "more": 1},
                         {key: value for key, value in self.document.items() if key != "elf_sha256"}):
            self.refuse("ABI or identity mismatch", document)
        for value in ("0" * 63, "0" * 65, "A" * 64, None, 5):
            self.refuse("invalid ELF identity", {**self.document, "elf_sha256": value})
        items = self.document["segments"]
        for value in ({"name": ".text"}, None, [], items + items[:1]):
            self.refuse("invalid firmware segments", {**self.document, "segments": value})
        for item in (None, {**items[0], "more": 1}, {"name": ".text"}):
            self.refuse("malformed firmware segment", {**self.document, "segments": [item]})

    def test_segments(self):
        for name, field, values in ((".data", "name", (".rodata", ["x"], None, ".text", ".bss")), (".data", "address", (RAM + 2, float(RAM), None)),
                                    (".data", "size", (0, -4, 6, 16388, 4.0, None))):
            for value in values:
                self.document["segments"] = [self.segments[".text"], self.segments[".bss"], {**self.segments[name], field: value}]
                with self.subTest(field=field, value=value):
                    self.refuse("invalid firmware address or length")
        code = self.segments[".text"]
        self.refuse("invalid firmware address or length", {**self.document, "segments": [{**code, "address": False}]})

    def test_memory(self):
        limit = RAM + 16384 - 1024                                                      # the stack keeps its kilobyte
        bss = {**self.segments[".bss"], "address": limit - 8}
        self.inspect({**self.document, "segments": [self.segments[".text"], bss]})
        for changes in (dict(address=limit - 4), dict(address=RAM - 4), dict(address=0), dict(size=16384 - 4)):
            self.refuse("outside DMEM budget: .bss", {**self.document, "segments": [self.segments[".text"], {**self.segments[".bss"], **changes}]})
        whole = struct.pack("<I", NOP) * 4096
        full = {**self.segments[".text"], "size": 16384, "data_hex": whole.hex(), "sha256": sha(whole)}
        self.assertEqual(self.inspect({**self.document, "segments": [full]})[1], whole)
        self.refuse("outside IMEM budget: .text", {**self.document, "segments": [{**full, "address": 4}]})
        self.refuse("start at ASIC reset entry", {**self.document, "segments": [{**self.segments[".text"], "address": 4}]})

    def test_payload(self):
        code, data = self.segments[".text"], self.segments[".data"]
        for value in (None, 5, code["data_hex"].upper().replace("0", "A"), " " + code["data_hex"], code["data_hex"] + "\n\n"):
            self.refuse("non-canonical firmware payload", {**self.document, "segments": [{**code, "data_hex": value}]})
        short = {**code, "data_hex": CODE[:4].hex(), "sha256": sha(CODE[:4])}
        filled = {**self.segments[".bss"], "data_hex": bytes(8).hex(), "sha256": sha(bytes(8))}
        for item in (short, filled, {**code, "sha256": sha(DATA)}):
            self.refuse("payload integrity mismatch", {**self.document, "segments": [item]})
        self.refuse("missing ROM", {**self.document, "segments": [data]})
        self.refuse("nonadjacent data and BSS", {**self.document, "segments": [code, data, {**self.segments[".bss"], "address": RAM + 8}]})
        for kept in ([code], [code, data], [code, self.segments[".bss"]]):
            self.inspect({**self.document, "segments": kept})

    def test_an_unknown_instruction_is_named(self):
        code = struct.pack("<2I", NOP, 0)
        item = {**self.segments[".text"], "data_hex": code.hex(), "sha256": sha(code)}
        self.refuse("unsupported instruction at ROM offset 0x4", {**self.document, "segments": [item]})


class InstructionTests(unittest.TestCase):
    def test_the_checker_and_the_simulator_know_the_same_instructions(self):
        """FaultSim equals Spike and the RTL on what is an instruction; here every opcode, funct3 and funct7 is compared."""
        for opcode in range(128):
            for f3 in range(8):
                for f7 in range(128):
                    word = f7 << 25 | f3 << 12 | opcode
                    machine = CORE.Machine([word])
                    machine.step()
                    self.assertEqual(FW.supported(word), machine.halt is None or machine.halt[0] != 1, f"{word:08x}")
        for word in (0x73, 0x00100073, 0x00200073, 0x10500073, 0x30200073, 0x000000F3, 0x00001073):
            machine = CORE.Machine([word])
            machine.step()
            self.assertEqual(FW.supported(word), machine.halt[0] != 1, f"{word:08x}")


if __name__ == "__main__":
    unittest.main()
