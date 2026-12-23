"""LAB04 on the PYNQ-Z2: load images into the LAB04 shell, run them and keep every status write with its clock cycle.

The same code drives the simulated shell (tests/lab04_shell.py) and the board; only read() and write() differ. It judges
nothing: it checks that the load and the transfer are intact and writes down what the hardware reported. The comparison
with the simulation and with the reference is made afterwards on another computer (tests/audit_lab04_board.py).

On the board (as root, in the bundle folder):  python3 host.py <out folder> [--only B4,B5]
"""
import hashlib
import json
import struct
import sys
import time
import zlib
from pathlib import Path

import numpy as np

CTRL, STAT, BOOT_ADDR, BOOT_DATA, BOOT_COUNT, BOOT_CRC = 0x00, 0x04, 0x08, 0x0C, 0x10, 0x14
LAST, BSS_END, STACK_LOW, TRACE_COUNT, TRACE_INDEX, TRACE_CYCLE = 0x18, 0x1C, 0x20, 0x24, 0x28, 0x2C
TRACE_WORD, TRACE_CRC, CYCLE_LO, CYCLE_HI, BAD_ACCESS, ID, TAG = 0x30, 0x34, 0x38, 0x3C, 0x40, 0x44, 0x48
SHELL_ID, BASE = 0x4C340001, 0x43C00000
WORDS = 4096                                          # in each of the two memories


class Shell:
    """One shell. A subclass gives read(address), write(address, value), boot(words) and wait(limit in clocks)."""

    def identify(self, tag):
        found = self.read(ID), self.read(TAG)
        if found != (SHELL_ID, tag):
            raise RuntimeError(f"wrong shell: ID {found[0]:08x} TAG {found[1]:08x}, wanted TAG {tag:08x}")

    def run(self, text, data, last, bss_end, limit, stops):
        """Load both memories, run until the program is done, and return what the registers and the recorder say.
        text, data: arrays of 4096 words. stops: the core has a halt output, which must follow the end of the program."""
        self.write(CTRL, 0)
        for base, words in ((0x00000000, text), (0x10000000, data)):
            self.write(BOOT_ADDR, base)
            self.boot(words)
        want = zlib.crc32(np.concatenate([text, data]).astype("<u4").tobytes())
        got = self.read(BOOT_COUNT), self.read(BOOT_CRC), self.read(STAT)
        if got[:2] != (2 * WORDS, want) or got[2] & 9:
            raise RuntimeError(f"the image did not arrive: count {got[0]}, crc {got[1]:08x} for {want:08x}, status {got[2]:08x}")
        self.write(LAST, last)
        self.write(BSS_END, bss_end)
        self.write(CTRL, 1)
        seconds = self.wait(limit)
        status = self.read(STAT)
        for _ in range(5000):
            if not (stops and status & 2) or status & 4:
                break
            status = self.read(STAT)
        cycles = self.read(CYCLE_LO)
        cycles |= self.read(CYCLE_HI) << 32
        count = self.read(TRACE_COUNT)
        self.write(TRACE_INDEX, 0)
        trace = np.empty((count, 2), "<u4")
        for row in range(count):                      # reading the word moves on to the next entry
            trace[row, 1] = self.read(TRACE_CYCLE)
            trace[row, 0] = self.read(TRACE_WORD)
        if zlib.crc32(trace.tobytes()) != self.read(TRACE_CRC):
            raise RuntimeError("the recorder was not read back correctly")
        result = dict(done=bool(status & 2), halted=bool(status & 4), overflow=bool(status & 16), cause=status >> 8 & 0xff,
                      cycles=cycles, bad_access=self.read(BAD_ACCESS), stack_low=self.read(STACK_LOW), seconds=seconds)
        self.write(CTRL, 0)
        return result, trace


def board_registers():
    """The registers as a uint32 view of /dev/mem, one bus access for each element (as in the G8, G10 and G10b board runs)."""
    import mmap
    import os
    memory = os.open("/dev/mem", os.O_RDWR | os.O_SYNC)
    return np.frombuffer(mmap.mmap(memory, 0x1000, mmap.MAP_SHARED, mmap.PROT_READ | mmap.PROT_WRITE, offset=BASE), np.uint32)


class BoardShell(Shell):
    """The shell in the programmable logic."""

    def __init__(self, bitstream, mhz):
        from pynq import Overlay
        from pynq.ps import Clocks
        self.overlay = Overlay(str(bitstream))
        self.registers = board_registers()
        self.mhz = float(Clocks.fclk0_mhz)
        if abs(self.mhz - mhz) > 0.01 * mhz:
            raise RuntimeError(f"the clock is {self.mhz} MHz, wanted {mhz}")

    def read(self, address):
        return int(self.registers[address >> 2])

    def write(self, address, value):
        self.registers[address >> 2] = value

    def boot(self, words):
        registers, where = self.registers, BOOT_DATA >> 2
        for word in words:
            registers[where] = word

    def wait(self, limit):
        start, budget = time.perf_counter(), limit / (self.mhz * 1e6) + 1
        while not self.read(STAT) & 2 and time.perf_counter() - start < budget:
            time.sleep(0.0002)
        return time.perf_counter() - start


def main():
    out, here = Path(sys.argv[1]), Path(__file__).resolve().parent
    only = sys.argv[3].split(",") if sys.argv[2:3] == ["--only"] else None
    plan = json.loads((here / "plan.json").read_bytes())
    for name, digest in plan["files"].items():        # nothing is loaded that the plan does not name
        if hashlib.sha256((here / name).read_bytes()).hexdigest() != digest:
            raise SystemExit(f"{name} is not the file of the plan")
    out.mkdir()
    for build in plan["builds"]:
        configs = [c for c in build["configs"] if not only or c in only]
        if not configs:
            continue
        shell = BoardShell(here / build["bitstream"], build["mhz"])
        shell.identify(build["tag"])
        for config in configs:
            start, rows, traces = time.time(), {}, {}
            with np.load(here / f"{config}.npz") as images:
                for run in plan["runs"][config]:
                    try:
                        text = np.full(WORDS, build["fill"], "<u4")
                        code, data = images[run["text"]], images[run["data"]]
                        text[:len(code)] = code
                        memory = np.zeros(WORDS, "<u4")
                        memory[:len(data)] = data
                        stream = images[run["stream"]]          # the samples of this patient, at their place in the data
                        memory[run["stream_at"]:run["stream_at"] + len(stream)] = stream
                        if hashlib.sha256(text.tobytes() + memory.tobytes()).hexdigest() != run["memory_sha256"]:
                            raise RuntimeError("the image is not the one that was simulated")
                        rows[run["key"]], traces[run["key"]] = shell.run(text, memory, run["last"], run["bss_end"],
                                                                         run["limit"], build["stops"])
                    except Exception as error:                  # a failure stays in the record, the next run goes on
                        rows[run["key"]] = dict(error=f"{type(error).__name__}: {error}")
            np.savez_compressed(out / f"{config}.traces.npz", **traces)
            record = dict(config=config, bitstream_sha256=plan["files"][build["bitstream"]], clock_mhz=shell.mhz, tag=build["tag"],
                          plan_sha256=hashlib.sha256((here / "plan.json").read_bytes()).hexdigest(),
                          host_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(), started_board_clock=start,
                          seconds=round(time.time() - start, 1), runs=rows,
                          traces_sha256=hashlib.sha256((out / f"{config}.traces.npz").read_bytes()).hexdigest())
            (out / f"{config}.json").write_text(json.dumps(record, indent=1))
            bad = [key for key, row in rows.items() if "error" in row or not row["done"]]
            print(config, len(rows), "runs,", len(bad), "not done,", record["seconds"], "s", bad[:3], flush=True)


if __name__ == "__main__":
    main()
