"""Compiled H2T firmware against h2t_arch.md v0.3 (hardware 7923f5b)."""

from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SDK = Path("packages/fault-sdk")
HAL = SDK / "h2t"
sys.path[:0] = [str(ROOT / SDK), str(ROOT / "packages/fault-sim")]
from build_v2 import LINK, LIMIT_STACK  # noqa: E402
from bus import Ram  # noqa: E402
from h2t import H2TMachine, Trap  # noqa: E402

# Draft §2. The existing SDK linker layout fits both maps.
DMEM, RAM_SIZE = 0x10000000, 16 * 1024
TOOLCHAIN = "/mnt/e/Codex/fault-v-ecosystem/.tooling/gnu-riscv/usr/bin/riscv64-unknown-elf"
PREAMBLE = '#include "h2t_hal.h"\nvolatile uint32_t result[8];\n'
USER_PMP = """
int main(void)
{
    // Draft §7: TOR RX for IMEM, NAPOT RW for the 16 KiB of DMEM.
    H2T_CSR_WRITE(pmpaddr0, 0x4000u >> 2);
    H2T_CSR_WRITE(pmpaddr1, (0x10000000u >> 2) | ((0x4000u >> 3) - 1u));
    H2T_CSR_WRITE(pmpcfg0, 0x1b0du);
    h2t_enter_user(user);
}
"""


def tool_output(command):
    completed = subprocess.run(command, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                               text=True, errors="replace", timeout=60)
    if completed.returncode:
        raise RuntimeError(f"{command!r} exited {completed.returncode}\n{completed.stdout}")
    return completed.stdout


class H2THalTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if sys.platform == "win32":
            wsl = ["wsl", "-d", "Ubuntu-D"]
            try:
                directory = tool_output([*wsl, "--", "wslpath", "-a", ROOT.as_posix()]).strip()
            except (OSError, RuntimeError) as exc:
                raise unittest.SkipTest("needs the WSL distribution Ubuntu-D; the Linux host suite runs it") from exc
            cls.runner, cls.prefix = [*wsl, "--cd", directory, "--"], TOOLCHAIN
        else:
            cls.runner, cls.prefix = [], "riscv64-unknown-elf"
            if not shutil.which(f"{cls.prefix}-gcc"):
                raise unittest.SkipTest("RISC-V bare-metal GCC is unavailable")

    def build(self, source, enable_traps):
        scratch = ROOT / ".tooling"
        scratch.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="h2t-hal-", dir=scratch) as directory:
            work = Path(directory).relative_to(ROOT)
            (ROOT / work / "firmware.c").write_text(PREAMBLE + source, encoding="utf-8", newline="\n")
            (ROOT / work / "firmware.ld").write_text(
                LINK.format(imem=0, imem_size=16 * 1024, dmem=DMEM, dmem_size=RAM_SIZE, stack=LIMIT_STACK),
                encoding="ascii", newline="\n",
            )

            def tool(name, *args):
                return tool_output([*self.runner, f"{self.prefix}-{name}", *args])

            elf = (work / "firmware.elf").as_posix()
            trap_flag = ["-DH2T_ENABLE_TRAPS"] if enable_traps else []
            tool("gcc", "-march=rv32im_zicsr", "-mabi=ilp32", "-O2", "-Wall", "-Wextra", "-Werror",
                 "-ffreestanding", "-nostdlib", "-msmall-data-limit=0", "-mno-relax", *trap_flag,
                 "-Wl,--no-relax", "-I", HAL.as_posix(), "-T", (work / "firmware.ld").as_posix(),
                 (HAL / "crt0_h2t.S").as_posix(), (HAL / "h2t_hal.c").as_posix(),
                 (work / "firmware.c").as_posix(), "-o", elf)
            for section in ("text", "data"):
                tool("objcopy", "-O", "binary", "-j", f".{section}", elf, (work / section).as_posix())
            symbols = {parts[2]: int(parts[0], 16)
                       for line in tool("nm", "--defined-only", elf).splitlines()
                       if len(parts := line.split()) == 3}
            text = [word for (word,) in struct.iter_unpack("<I", (ROOT / work / "text").read_bytes())]
            ram = Ram([(DMEM, DMEM + RAM_SIZE)])
            for index, (word,) in enumerate(struct.iter_unpack("<I", (ROOT / work / "data").read_bytes())):
                ram.write(symbols["__data_start"] + index * 4, word)
        return H2TMachine(text, ram), ram, symbols

    def run_firmware(self, source, *, enable_traps=True, mtime=0, plic_source=None):
        machine, ram, symbols = self.build(source, enable_traps)
        machine.clint.mtime = mtime
        if plic_source is not None:
            machine.plic.levels[plic_source] = True
        address = symbols["result"]
        traps = []
        for _ in range(4000):
            record = machine.step()
            if isinstance(record, Trap):
                traps.append((record.cause, record.tval, record.priv))
            if machine.halt is not None or ram.words.get(address):
                break
        else:
            self.fail(f"firmware timed out at PC {machine.pc:#x}, traps {traps[-5:]}")
        if enable_traps:
            self.assertIsNone(machine.halt, f"unexpected halt after traps {traps}")
            self.assertEqual(ram.read(address), 1)  # Fixture's completion marker.
        results = [ram.read(address + 4 * index) for index in range(1, 8)]
        return machine, traps, results

    def test_timer_interrupt(self):
        machine, traps, result = self.run_firmware("""
void h2t_on_mti(void)
{
    h2t_mtimecmp_set(UINT64_MAX);
    result[1]++;
    result[2] = (uint32_t)(h2t_mtime() >> 32);
}
int main(void)
{
    result[3] = H2T_CSR_READ(mip) & H2T_MIE_MTIE;
    h2t_mtimecmp_set(h2t_mtime() + 512);
    H2T_CSR_SET(mie, H2T_MIE_MTIE);
    H2T_CSR_SET(mstatus, H2T_MSTATUS_MIE);
    while (!result[1]) {}
    result[0] = 1;
    return 0;
}
""", mtime=0x00000001FFFFFF00)
        # §5, §6.2: MTIP starts asserted. One MTI follows reprogramming and the low-word rollover.
        self.assertEqual(traps, [(0x80000007, 0, 3)])
        self.assertEqual(result[:3], [1, 2, 0x80])
        self.assertEqual(machine.clint.mtimecmp, 0xFFFFFFFFFFFFFFFF)
        self.assertEqual(machine.mip() & (1 << 7), 0)

    def test_software_interrupt(self):
        machine, traps, result = self.run_firmware("""
void h2t_on_msi(void)
{
    h2t_msip_set(0);
    result[1]++;
}
int main(void)
{
    H2T_CSR_SET(mie, H2T_MIE_MSIE);
    H2T_CSR_SET(mstatus, H2T_MSTATUS_MIE);
    h2t_msip_set(1);
    while (!result[1]) {}
    result[0] = 1;
    return 0;
}
""")
        # §5, §6.1: MSIP raises MSI and clearing it deasserts the level.
        self.assertEqual(traps, [(0x80000003, 0, 3)])
        self.assertEqual(result[0], 1)
        self.assertEqual(machine.mip() & (1 << 3), 0)

    def test_plic_claim_and_complete(self):
        machine, traps, result = self.run_firmware("""
void h2t_on_mei(void)
{
    unsigned source = h2t_plic_claim();
    result[1] = source;
    result[2] = h2t_plic_claim();
    h2t_plic_complete(source);
    source = h2t_plic_claim();
    result[3] = source;
    h2t_plic_complete(source);
    h2t_plic_enable(0);
}
int main(void)
{
    h2t_plic_priority(7, 3);
    h2t_plic_enable(1u << 7);
    h2t_plic_threshold(3);
    result[4] = h2t_plic_claim();
    H2T_CSR_SET(mie, H2T_MIE_MEIE);
    H2T_CSR_SET(mstatus, H2T_MSTATUS_MIE);
    h2t_plic_threshold(2);
    while (!result[1]) {}
    result[0] = 1;
    return 0;
}
""", plic_source=7)
        # §5, §6.2: MEI, no re-claim while in flight, re-pend while high after completion.
        self.assertEqual(traps, [(0x8000000B, 0, 3)])
        self.assertEqual(result[:4], [7, 0, 7, 0])
        self.assertEqual(machine.mip() & (1 << 11), 0)

    def test_user_ecall_returns_to_user(self):
        machine, traps, result = self.run_firmware("""
uint32_t h2t_on_syscall(uint32_t number, uint32_t argument)
{
    result[1] = number;
    result[2] = argument;
    result[3] = H2T_CSR_READ(mcause);
    return argument + 1;
}
static void user(void)
{
    result[4] = h2t_ecall(7, 41);
    result[0] = 1;
    for (;;) {}
}
""" + USER_PMP)
        # §4: U ecall enters M with cause 8 and mtval 0; mret returns to U.
        # The fixture's syscall increments its argument.
        self.assertEqual(traps, [(8, 0, 0)])
        self.assertEqual(result[:4], [7, 41, 8, 42])
        self.assertEqual(machine.mode, 0)

    def test_illegal_instruction_in_user(self):
        machine, traps, result = self.run_firmware("""
uint32_t h2t_on_exception(uint32_t cause, uint32_t epc, uint32_t tval)
{
    result[1] = cause;
    result[2] = tval;
    return epc + 4;
}
static void user(void)
{
    __asm__ volatile (".word 0xffffffff");
    result[0] = 1;
    for (;;) {}
}
""" + USER_PMP)
        # §4: mtval contains the illegal instruction; advancing mepc resumes in U.
        self.assertEqual(traps, [(2, 0xFFFFFFFF, 0)])
        self.assertEqual(result[:2], [2, 0xFFFFFFFF])
        self.assertEqual(machine.mode, 0)

    def test_default_ebreak_halts_like_h2(self):
        machine, traps, _ = self.run_firmware("int main(void) { return 42; }", enable_traps=False)
        # §3.1: halt cause 9, fault_pc at crt0's ebreak, fault_addr 0, no trap CSR writes.
        ebreak_pc = machine.words.index(0x00100073) * 4
        self.assertEqual(machine.halt, (9, ebreak_pc, 0))
        self.assertEqual(traps, [])
        self.assertEqual([machine.csr[name] for name in ("mepc", "mcause", "mtval")], [0, 0, 0])
        self.assertEqual(machine.csr["mstatus"], 0x1800)
        self.assertEqual(machine.csr["mfvhalt"], 1)
        self.assertEqual(machine.registers[10], 42)  # main returned to crt0.


if __name__ == "__main__":
    unittest.main()
