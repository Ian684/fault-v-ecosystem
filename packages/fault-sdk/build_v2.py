"""Build user C firmware for the locked Fault-V 2.0 board target (fv2-pynq-k4_75).

The memory map, ISA string and target identity come from the locked manifest. The output is a load list
of (CPU address, word) pairs for the AXI word loader the manifest describes (IMEM .text, then DMEM data),
plus an independent opcode check of every IMEM word: only RV32I, Zmmul and the declared custom-0 rows pass.
"""
import json

MARCH = "rv32i_zmmul"
SUPERSETS = ("rv32im_zicsr",)
LIMIT_STACK = 768

START = """    .section .text.start,"ax",@progbits
    .globl _start
_start:
    la sp, __stack_top
    la t0, __bss_start
    la t1, __bss_end
1:  bgeu t0, t1, 2f
    sw zero, 0(t0)
    addi t0, t0, 4
    j 1b
2:  call main
    li t0, FV2_PROGRAM_STATUS
    sw a0, 0(t0)
    ebreak
3:  j 3b
"""

LINK = """ENTRY(_start)
MEMORY {{
    IMEM (rx) : ORIGIN = 0x{imem:08x}, LENGTH = {imem_size}
    DMEM (rw) : ORIGIN = 0x{dmem:08x}, LENGTH = {dmem_size}
}}
SECTIONS {{
    .text : {{ KEEP(*(.text.start)) *(.text .text.*) }} > IMEM
    /* IMEM has no data-read path: constants live in DMEM with the initialized data. */
    .data : ALIGN(4) {{ __data_start = .; *(.rodata .rodata.* .srodata .srodata.*) *(.data .data.* .sdata .sdata.*)
                       . = ALIGN(4); __data_end = .; }} > DMEM
    .bss (NOLOAD) : ALIGN(4) {{ __bss_start = .; *(.bss .bss.* .sbss .sbss.* COMMON) . = ALIGN(4); __bss_end = .; }} > DMEM
    __stack_top = ORIGIN(DMEM) + LENGTH(DMEM);
    ASSERT(__stack_top - __bss_end >= {stack}, "less than {stack} bytes of stack")
    /DISCARD/ : {{ *(.comment) *(.riscv.attributes) *(.note*) *(.eh_frame*) }}
}}
"""


def regions(manifest):
    return {name: (int(base, 16), size) for name, (base, size) in manifest["abi"]["memory_map"].items()}


def header(manifest):
    lines = ["/* Generated from the locked 2.0 target manifest. */", "#ifndef FV2_TARGET_H", "#define FV2_TARGET_H",
             "#define FV2_REG32(address) (*(volatile unsigned *)(address))"]
    for name, (base, size) in regions(manifest).items():
        lines += [f"#define FV2_{name.upper()} 0x{base:08x}u", f"#define FV2_{name.upper()}_SIZE {size}u"]
    lines += ["#define FV2_STREAM_IN (FV2_STREAM_IO + 0x0u)", "#define FV2_STREAM_LEVEL (FV2_STREAM_IO + 0x4u)",
              "#define FV2_STREAM_OUT (FV2_STREAM_IO + 0x8u)",
              "static inline unsigned fv2_stream_read(void) { return FV2_REG32(FV2_STREAM_IN); }",
              "static inline void fv2_stream_write(unsigned word) { FV2_REG32(FV2_STREAM_OUT) = word; }",
              "#endif", ""]
    return "\n".join(lines)


def illegal(word):
    """None if the word is an RV32I, Zmmul or declared custom-0 instruction, else the reason."""
    opcode, f3, f7 = word & 127, (word >> 12) & 7, word >> 25
    if word & 3 != 3:
        return "compressed or invalid encoding"
    if opcode in (0x37, 0x17, 0x6F):
        return None
    if opcode == 0x67:
        return None if f3 == 0 else "JALR funct3"
    if opcode == 0x63:
        return None if f3 in (0, 1, 4, 5, 6, 7) else "branch funct3"
    if opcode == 0x03:
        return None if f3 in (0, 1, 2, 4, 5) else "load funct3"
    if opcode == 0x23:
        return None if f3 in (0, 1, 2) else "store funct3"
    if opcode == 0x13:
        if f3 == 1:
            return None if f7 == 0 else "shift funct7"
        if f3 == 5:
            return None if f7 in (0, 32) else "shift funct7"
        return None
    if opcode == 0x33:
        if f7 == 0 or (f7 == 32 and f3 in (0, 5)):
            return None
        if f7 == 1:
            return None if f3 < 4 else "divide/remainder is not in Zmmul"
        return "register op funct7"
    if opcode == 0x0F:
        return None if f3 == 0 else "FENCE.I or unknown fence"
    if opcode == 0x73:
        return None if word in (0x00000073, 0x00100073) else "CSR or privileged instruction"
    if opcode == 0x0B:
        return None if (f7 == 0 and f3 < 4) or f7 == 1 else "undeclared custom-0 row"
    return f"opcode 0x{opcode:02x} outside the target ISA"


def build(work, sources, execute, manifest, entry, *, include_dirs=(), cflags=(), linux=()):
    """Compile, link and check; returns the image description and the load list."""
    # A superset target (fv2-pynq-h2t-k4_62, ADR 0041) runs rv32i_zmmul images as a declared subset; its own
    # extensions (divide, Zicsr, traps) are not emitted, and illegal() below still rejects them in the image.
    if manifest["isa"]["march"] not in (MARCH, *SUPERSETS):
        raise ValueError("UNSUPPORTED_TARGET: manifest ISA differs from the SDK's rv32i_zmmul support")
    mem = regions(manifest)
    (work / "fv2_target.h").write_text(header(manifest), encoding="ascii", newline="\n")
    status = mem["program_status"][0]
    (work / "start.S").write_text(f"#define FV2_PROGRAM_STATUS 0x{status:08x}\n" + START, encoding="ascii", newline="\n")
    (work / "fv2.ld").write_text(LINK.format(imem=mem["imem"][0], imem_size=mem["imem"][1], dmem=mem["dmem"][0],
                                             dmem_size=mem["dmem"][1], stack=LIMIT_STACK), encoding="ascii", newline="\n")

    def call(tool, argv, log):
        return execute([*linux, f"riscv64-unknown-elf-{tool}", *argv], work, log)

    call("gcc", ["--version"], "gcc-version")
    call("gcc", [f"-march={MARCH}", "-mabi=ilp32", "-O2", "-Wall", "-Wextra", "-Werror", "-ffreestanding",
                 "-fno-builtin", "-fno-stack-protector", "-nostdlib", "-nostartfiles", "-msmall-data-limit=0",
                 "-mno-relax", "-ffunction-sections", "-fdata-sections", "-I.",
                 *[f"-I{path}" for path in include_dirs], *cflags,
                 "-Wl,--gc-sections,--no-relax,-Map=firmware.map", "-T", "fv2.ld", "start.S", *sources,
                 "-lgcc", "-o", "firmware.elf"], "link")
    call("objdump", ["-d", "firmware.elf"], "disassembly")
    call("objcopy", ["-O", "binary", "-j", ".text", "firmware.elf", "imem.bin"], "dump-imem")
    call("objcopy", ["-O", "binary", "-j", ".data", "firmware.elf", "dmem.bin"], "dump-dmem")
    symbols = {parts[2]: int(parts[0], 16)
               for line in call("nm", ["--defined-only", "firmware.elf"], "symbols").splitlines()
               if len(parts := line.split()) == 3}
    text, data = (work / "imem.bin").read_bytes(), (work / "dmem.bin").read_bytes()
    if symbols.get("_start") != mem["imem"][0] or not text or len(text) % 4 or len(text) > mem["imem"][1]:
        raise ValueError("invalid IMEM image")
    if len(data) % 4 or len(data) != symbols["__data_end"] - symbols["__data_start"]:
        raise ValueError("invalid DMEM data image")
    imem = [int.from_bytes(text[i:i + 4], "little") for i in range(0, len(text), 4)]
    dmem = [int.from_bytes(data[i:i + 4], "little") for i in range(0, len(data), 4)]
    bad = [(4 * index, f"{word:08x}", reason) for index, word in enumerate(imem) if (reason := illegal(word))]
    if bad:
        raise ValueError(f"UNSUPPORTED_OP: {bad[:4]}")
    loads = [(mem["imem"][0] + 4 * i, word) for i, word in enumerate(imem)]
    loads += [(symbols["__data_start"] + 4 * i, word) for i, word in enumerate(dmem)]
    (work / "load.hex").write_text("".join(f"{addr:08x} {word:08x}\n" for addr, word in loads), encoding="ascii",
                                   newline="\n")
    image = {"target": entry["id"], "contract_sha256": entry["contract_sha256"],
             "hardware_commit": entry["hardware_commit"], "march": MARCH, "target_march": manifest["isa"]["march"],
             "entry": symbols["_start"],
             "imem_words": len(imem), "dmem_base": symbols["__data_start"], "dmem_words": len(dmem),
             "stack_bytes": mem["dmem"][0] + mem["dmem"][1] - symbols["__bss_end"],
             "zmmul_instructions": sum(1 for word in imem if word & 127 == 0x33 and word >> 25 == 1),
             "custom_instructions": sum(1 for word in imem if word & 127 == 0x0B)}
    (work / "image.json").write_text(json.dumps(image, indent=2) + "\n", encoding="ascii", newline="\n")
    return image, imem, dmem, loads
