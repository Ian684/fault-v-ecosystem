"""LAB04 shell in simulation: stage the sources, build the four shells, link the images of B0 to B5 and run them.

The shell (tests/lab04_board/shell.sv) is the same source that goes on the PYNQ-Z2, and host.py drives both. See
docs/adr/0057-lab04-own-cores-and-board.md.
"""
import hashlib
from pathlib import Path
import subprocess
import sys
import time

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "tests"), str(ROOT / "tests/lab04_board")]
import host  # noqa: E402
from lab04_checks import require  # noqa: E402
import run_lab04_ecg as pilot  # noqa: E402
from run_lab04 import FREEZE, blob, export  # noqa: E402
import run_lab04 as probe  # noqa: E402

BOARD = ROOT / "tests/lab04_board"
EBREAK, JUMP_SELF = 0x00100073, 0x0000006F            # what the testbenches put in unused code memory
# shell: (define, number that the build carries, fill of unused code, has a halt output)
SHELLS = {"soc10": ("CORE_SOC", 0xB0, EBREAK, True), "zmmul": ("CORE_SOC", 0xB3, EBREAK, True),
          "pico": ("CORE_PICO", 0xB4, EBREAK, True), "cv32": ("CORE_CV32", 0xB5, JUMP_SELF, False)}
# configuration: (shell, compiler flags) as hardware ADR-0027 defines them; B2 also needs its three job thresholds
CONFIGS = {"B0": ("soc10", ["-march=rv32i", "-DPLAIN_C"]), "B1": ("soc10", ["-march=rv32i"]),
           "B2": ("soc10", ["-march=rv32i", "-DB2_ACCEL"]), "B3": ("zmmul", ["-march=rv32i_zmmul", "-DPLAIN_C"]),
           "B4": ("pico", ["-march=rv32im", "-DPLAIN_C"]), "B5": ("cv32", ["-march=rv32im", "-DB5_XPULP", "-DPLAIN_C"])}
FLAGS = ["--cc", "--exe", "--build", "-O3", "--x-assign", "unique", "--x-initial", "unique", "-Wno-fatal", "-Wno-BLKANDNBLK",
         "--top-module", "lab04_shell", "-o", "sim", "-CFLAGS", "-O3 -march=native"]


def stage(work):
    """Sources of all cores at their pinned commits, the firmware of LAB04 and the shell."""
    pilot.stage(work)
    export(probe.HW, FREEZE, "final/design/rtl", work)
    (work / "sram.sv").write_bytes(blob("rtl/fpga/sky130_sram_fpga.sv"))
    for name in ("shell.sv", "shell_top.v", "harness.cpp"):
        (work / name).write_bytes((BOARD / name).read_bytes())


def sources(work, shell):
    """The files of one shell, packages first."""
    if shell in ("soc10", "zmmul"):
        folder = work / ("final/design/rtl" if shell == "soc10" else "v2/rtl/v1_zmmul_p")
        packages = [folder / "fault_v_pkg.sv", folder / "a_stream_pkg.sv"]
        files = [*packages, *sorted(p for p in folder.glob("*.sv") if p not in packages and p.name != "fault_v_asic_top.sv"),
                 work / "sram.sv"]
    elif shell == "pico":
        files = [work / "picorv32.v"]
    else:
        lines = [s.strip() for s in (work / "cv32e40p_manifest.flist").read_text(encoding="utf8").splitlines()]
        files = [work / s.replace("${DESIGN_RTL_DIR}", "rtl") for s in lines
                 if s.startswith("${DESIGN_RTL_DIR}") and not any(t in s for t in ("tb_wrapper", "tracer"))]
    return [*files, work / "shell.sv"]


def build(work, shells=tuple(SHELLS), jobs=4):
    log = []
    for shell in shells:
        define, tag, _, _ = SHELLS[shell]
        include = [f"-I{work / 'rtl/include'}"] if shell == "cv32" else []
        done = subprocess.run(["nice", "-n", "10", "verilator", *FLAGS, "-j", str(jobs), "--Mdir", str(work / f"shell_{shell}"),
                               f"-D{define}", f"-GTAG=32'h{tag:x}", *include, *map(str, sources(work, shell)), str(work / "harness.cpp")],
                              capture_output=True, text=True, cwd=work)
        log.append(f"== {shell}\n{done.stdout}{done.stderr}")
        require(done.returncode == 0, f"{shell}: {(done.stdout + done.stderr)[-3000:]}")
    return "\n".join(log)


def link(work, folder, config, source, elf, extra=()):
    """Compile one image with the flags of its configuration. Returns None when it does not fit."""
    done = subprocess.run(["riscv64-unknown-elf-gcc", *CONFIGS[config][1], *extra, "-mabi=ilp32", "-O2", "-Wall", "-Werror",
                           "-ffreestanding", "-nostdlib", "-nostartfiles", "-fno-builtin", "-DMODE_STREAM", "-DG10_LOGITS",
                           f"-I{folder}", "-T", work / "link.ld", work / "crt0.S", work / "fw.c", source, "-lgcc", "-o", elf],
                          capture_output=True, text=True)
    if done.returncode == 0:
        return elf
    require("overflow" in done.stderr or "will not fit" in done.stderr, done.stderr[-800:])
    return None


def image(work, run, config, item, x, extra=()):
    """Link the firmware with the samples x. Returns the two memories as the core finds them, and what the shell needs."""
    folder = work / f"{item['model']}_{item['hop']}_{item['hops']}"
    require(len(x) == item["hops"] * item["hop"], "other number of samples")
    (run / "x_stream.c").write_text("#include <stdint.h>\nconst int32_t X_LEN = %d;\nconst int8_t X_STREAM[%d] "
                                    "__attribute__((aligned(4))) = {%s};\n" % (len(x), len(x), ",".join(map(str, x))))
    elf = link(work, folder, config, run / "x_stream.c", run / "fw.elf", extra)
    require(elf, "the image does not fit")
    parts = {}
    for section in ("text", "data"):
        subprocess.run(["riscv64-unknown-elf-objcopy", "-O", "binary", "-j", "." + section, elf, run / section], check=True)
        raw = (run / section).read_bytes()
        parts[section] = np.frombuffer(raw + bytes(-len(raw) % 4), "<u4")
    text = np.full(host.WORDS, SHELLS[CONFIGS[config][0]][2], "<u4")
    data = np.zeros(host.WORDS, "<u4")
    text[:len(parts["text"])], data[:len(parts["data"])] = parts["text"], parts["data"]
    names = pilot.symbols(elf)
    return dict(text=text, data=data, code_words=len(parts["text"]), data_words=len(parts["data"]), bss_end=names["__bss_end"],
                last=0xF4000000 | item["hops"] - 1, stream_at=(names["X_STREAM"] - pilot.RAM) // 4,
                elf_sha256=hashlib.sha256(elf.read_bytes()).hexdigest(),
                memory_sha256=hashlib.sha256(text.tobytes() + data.tobytes()).hexdigest())


class SimShell(host.Shell):
    def __init__(self, program, seed=1):
        self.process = subprocess.Popen(["nice", "-n", "10", str(program), "+verilator+rand+reset+2", f"+verilator+seed+{seed}"],
                                        stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.process.kill()
        self.process.wait()
        self.process.stdin.close()
        self.process.stdout.close()

    def ask(self, line, answers=1):
        self.process.stdin.write(line + "\n")
        if not answers:
            return None
        self.process.stdin.flush()
        reply = self.process.stdout.readline()
        require(reply, "the simulator stopped")
        return reply

    def read(self, address):
        return int(self.ask(f"R {address:x}"), 16)

    def write(self, address, value):
        self.ask(f"W {address:x} {value:x}", 0)

    def boot(self, words):
        self.ask(f"B {len(words)} " + " ".join(f"{int(w):x}" for w in words), 0)

    def wait(self, limit):
        start = time.monotonic()
        self.ask(f"G {limit}")
        return round(time.monotonic() - start, 2)

    def monitor(self):
        """Every status write as the driver saw it: its own clock count, the cycle of the shell and the word."""
        count = int(self.ask("M"))
        return [tuple(int(v, base) for v, base in zip(self.process.stdout.readline().split(), (10, 10, 16))) for _ in range(count)]


def text_log(config, result, trace, clocks, bss_end):
    """The run in the format of the LAB04 testbenches, so that their checks read it."""
    lines = [f"PORT {cycle} {10 * clock} {word:08x}" for (word, cycle), clock in zip(trace.tolist(), clocks)]
    last = trace[-1, 0] if len(trace) else 0
    halt = {"soc10": f"cause={result['cause']}", "zmmul": f"cause={result['cause']}", "pico": f"trap={int(result['halted'])}",
            "cv32": f"done={int(result['done'])}"}[CONFIGS[config][0]]
    lines.append(f"HALT {halt} status={last} cycles={result['cycles']} bad_access={result['bad_access']}")
    if not result["done"]:
        lines.append("TIMEOUT")
    lines.append(f"STACK {bss_end:08x} {result['stack_low']:08x}")
    return "\n".join(lines) + "\n"


def simulate(work, config, item, x, name, limit, extra=(), seed=1):
    """One run in the simulated shell. Returns (record, log)."""
    run = work / f"run_{name}"
    run.mkdir()
    made = image(work, run, config, item, x, extra)
    shell, stops = CONFIGS[config][0], SHELLS[CONFIGS[config][0]][3]
    with SimShell(work / f"shell_{shell}" / "sim", seed) as sim:
        sim.identify(SHELLS[shell][1])
        result, trace = sim.run(made["text"], made["data"], made["last"], made["bss_end"], limit, stops)
        seen = sim.monitor()
    require([(word, cycle) for _, cycle, word in seen] == [tuple(row) for row in trace.tolist()],
            f"{name}: the recorder of the shell missed or changed a status write")
    log = text_log(config, result, trace, [clock for clock, _, _ in seen], made["bss_end"])
    return dict(image_sha256=made["elf_sha256"], memory_sha256=made["memory_sha256"], seconds=result["seconds"],
                cycles=result["cycles"]), log
