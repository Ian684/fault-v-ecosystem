"""Build the register-only C smoke with a real RV32I/ILP32 GNU toolchain."""

import os
from pathlib import Path
import sys


def build(root, run_dir, execute, gcc_prefix):
    example = root / "examples" / "c-smoke"
    for name in ("main.c", "start.S", "asic.ld"):
        (run_dir / name).write_bytes((example / name).read_bytes())
    if sys.platform == "win32":
        wsl = ["wsl", "-d", os.environ.get("FAULT_V_WSL", "Ubuntu-D")]
        wsl_dir = execute([*wsl, "--", "wslpath", "-a", run_dir.as_posix()], run_dir, "wslpath").strip()
        launcher = [*wsl, "--cd", wsl_dir, "--"]
    else:
        launcher = []
    def call(executable, arguments, log):
        return execute([*launcher, f"{gcc_prefix}-{executable}", *arguments], run_dir, log)
    call("gcc", ["--version"], "gcc-version")
    call("gcc", ["-march=rv32i", "-mabi=ilp32", "-Os", "-ffreestanding", "-fno-builtin",
                 "-fno-stack-protector", "-nostdlib", "-nostartfiles", "-mno-relax",
                 "-Wl,--no-relax,-Map=smoke.map", "-T", "asic.ld", "start.S", "main.c",
                 "-o", "smoke.elf"], "build")
    call("readelf", ["-h", "-l", "-A", "smoke.elf"], "readelf")
    call("objdump", ["-d", "smoke.elf"], "disassembly")
    call("objcopy", ["-O", "binary", "-j", ".text", "smoke.elf", "firmware.bin"], "objcopy")
    binary = (run_dir / "firmware.bin").read_bytes()
    if not binary or len(binary) % 4 or len(binary) > 1024:
        raise ValueError("CPU smoke ROM must contain 1 to 256 aligned instructions")
    return [int.from_bytes(binary[i:i+4], "little") for i in range(0, len(binary), 4)]
