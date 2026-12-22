"""Build word-aligned Fault-V v1 ELF and emit its Harvard-safe UART image."""
import os
import sys


def build(root, work, execute, gcc_prefix, profile, *, application=None,
          extra_sources=(), compiler_runtime=False, cflags=()):
    for name in ("main.c", "start.S", "asic.ld"):
        source = application if name == "main.c" and application else root / "examples" / "soc-dma" / name
        (work / name).write_bytes(source.read_bytes())
    for source in extra_sources:
        (work / source.name).write_bytes(source.read_bytes())
    mmio = profile["mmio"]
    dmem = next(row for row in profile["memory_map"] if row["name"] == "DMEM")
    scratch = next(row for row in profile["memory_map"] if row["name"] == "scratch")
    constants = {"DMA_BASE": mmio["dma_base"], "ACC_BASE": mmio["accelerator_base"], "UART_DATA": mmio["uart_data"],
                 "GPIO_OUT": mmio["gpio_out"], "GPIO_IN": mmio["gpio_in"],
                 "DMEM_BASE": dmem["base"], "DMEM_SIZE": dmem["size"],
                 "SCRATCH_BASE": scratch["base"], "SCRATCH_SIZE": scratch["size"],
                 "JOB_OVERLAP_STATUS": 4 << mmio["job_status_bits"]["cause_lsb"]}
    constants.update({f"JOB_{name.upper()}": value for name, value in mmio["job_offsets"].items()})
    constants.update({f"JOB_{name.upper()}": value for name, value in mmio["job_control"].items()})
    constants.update({f"JOB_{name.upper()}": 1 << mmio["job_status_bits"][name] for name in ("busy", "done", "error")})
    header = "#define REG32(address) (*(volatile unsigned *)(address))\n"
    header += "".join(f"#define {name} 0x{value:x}u\n" for name, value in constants.items())
    (work / "mmio.h").write_text(header, encoding="ascii")
    linux = []
    if sys.platform == "win32":
        wsl = ["wsl", "-d", os.environ.get("FAULT_V_WSL", "Ubuntu-D")]
        translated = execute([*wsl, "--", "wslpath", "-a", work.as_posix()], work, "wslpath").strip()
        linux = [*wsl, "--cd", translated, "--"]

    def call(tool, args, log):
        return execute([*linux, f"{gcc_prefix}-{tool}", *args], work, log)

    def link(output, log):
        extra = [source.name for source in extra_sources if source.suffix == ".c"]
        sections = ["-ffunction-sections", "-fdata-sections", "-Wl,--gc-sections"] if compiler_runtime else []
        runtime = ["-lgcc"] if compiler_runtime else []
        call("gcc", ["-march=rv32i", "-mabi=ilp32", "-Os", "-Wall", "-Wextra", "-Werror",
                     "-ffreestanding", "-fno-builtin", "-fno-stack-protector", "-nostdlib",
                     "-nostartfiles", "-msmall-data-limit=0", "-mno-relax", *sections, *cflags,
                     f"-Wl,--no-relax,-Map={output}.map", "-T", "asic.ld", "start.S",
                     "init.S", "main.c", *extra, *runtime, "-o", f"{output}.elf"], log)

    def symbols(image):
        return {parts[2]: int(parts[0], 16)
                for line in call("nm", ["--defined-only", f"{image}.elf"], f"{image}-symbols").splitlines()
                if len(parts := line.split()) == 3}

    call("gcc", ["--version"], "gcc-version")
    init = (work / "init.S")
    stub = '.section .text.init,"ax",@progbits\n.globl init_data\ninit_data:\n'
    init.write_text(stub + "    ret\n", encoding="ascii")
    link("layout", "link-layout")
    preliminary = symbols("layout")
    call("objcopy", ["-O", "binary", "-j", ".data", "layout.elf", "initial-data.bin"], "dump-layout-data")
    data = (work / "initial-data.bin").read_bytes()
    if len(data) != preliminary["__data_end"] - preliminary["__data_start"] or len(data) % 4:
        raise ValueError("unaligned or incomplete ELF data image")
    code = [stub, "    la t0, __data_start\n"]
    # IMEM has no CPU data-read path. Materialize initialized data with ordinary DMEM stores.
    for i in range(0, len(data), 4):
        word = int.from_bytes(data[i:i + 4], "little")
        code.append(f"    li t1, 0x{word:08x}\n    sw t1, 0(t0)\n    addi t0, t0, 4\n")
    init.write_text("".join(code) + "    ret\n", encoding="ascii")
    link("firmware", "link-firmware")
    final = symbols("firmware")
    call("objcopy", ["-O", "binary", "-j", ".data", "firmware.elf", "final-data.bin"], "dump-final-data")
    for name in ("__data_start", "__data_end", "__bss_start", "__bss_end", "__stack_top"):
        if preliminary[name] != final[name]:
            raise ValueError(f"layout changed between links: {name}")
    if (work / "final-data.bin").read_bytes() != data:
        raise ValueError("link-dependent initialized data are unsupported")
    call("readelf", ["-h", "-l", "-SW", "-A", "firmware.elf"], "readelf")
    call("objdump", ["-d", "firmware.elf"], "disassembly")
    call("objcopy", ["-O", "binary", "-j", ".text", "firmware.elf", "firmware.bin"], "dump-imem")
    payload = (work / "firmware.bin").read_bytes()
    if not 0 < len(payload) <= 16384 or len(payload) % 4 or final["_start"] != 0:
        raise ValueError("invalid ASIC IMEM image")
    return payload, final
