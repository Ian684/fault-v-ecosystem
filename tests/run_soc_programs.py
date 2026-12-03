"""Run seeded full-SoC programs through the ASIC UART and compare all retirements."""
import argparse
from collections import Counter
from datetime import datetime, timezone
from itertools import zip_longest
import json
from pathlib import Path
import random
import sys
from uuid import uuid4

from isa_cases import EBREAK, branch, imm, load_value, store
from run_rtl import ROOT, execute, hardware_blob, load_profile, sha
from run_sdk_smoke import module_at
from soc_lifecycle_cases import job_lifecycle_cases


SEED = 0xFA01750C
FAMILIES = ("dma_copy", "dot4", "dma_validation", "dot4_validation",
            "mmio_read", "mmio_fault", "memory_lanes", "memory_fault",
            "jobs_disjoint", "jobs_conflict", "memory_edges",
            "mmio_widths", "job_register_reset", "unmapped_access")


class Program:
    def __init__(self, name, mmio, index):
        self.name = name
        self.words = []
        self.checks = {}
        self.cause, self.fault_addr = 9, 0
        self.abort = 0
        self.lifecycle_jobs = {}
        self.job_port = 0
        self.gpio, self.uart = index & 15, 0x30 + index % 64
        self.write(mmio["program_status"], 1)
        self.write(mmio["gpio_out"], 16 | self.gpio)
        self.write(mmio["uart_data"], self.uart)

    def write(self, address, value, kind=2):
        self.words.extend([*load_value(1, address), *load_value(2, value), store(kind, 1, 2, 0)])

    def read(self, address, expected, kind=2):
        rd = 8 + len(self.checks)
        self.words.extend([*load_value(1, address), imm(3, rd, kind, 1, 0)])
        self.checks[rd] = expected

    def fault(self, address, cause):
        self.cause, self.fault_addr = cause, address
        if cause in (4, 6):
            self.words.extend([*load_value(1, address), imm(3, 3, 2, 1, 0)])
        else:
            self.write(address, 0x123)

    def settle_job(self, turns=24):
        # Let the small pinned RTL job finish before reading status. Architectural
        # values are compared; polling-loop timing intentionally differs.
        self.words.extend([imm(0x13, 3, 0, 0, turns), imm(0x13, 3, 0, 3, -1), branch(1, 3, 0, -4)])

    def fill_words(self, address, count, word):
        self.words.extend([*load_value(4, address), *load_value(5, count), *load_value(6, word),
                           store(2, 4, 6, 0), imm(0x13, 4, 0, 4, 4),
                           imm(0x13, 5, 0, 5, -1), branch(1, 5, 0, -12)])


def signed_lanes(word):
    raw = word.to_bytes(4, "little")
    return [int.from_bytes(bytes([lane]), signed=True) for lane in raw]


def paired_jobs(p, mmio, a, b, dst, index, conflict, rng):
    dma = {name: mmio["dma_base"] + offset for name, offset in mmio["job_offsets"].items()}
    dot = {name: mmio["accelerator_base"] + offset for name, offset in mmio["job_offsets"].items()}
    words = 40 + index % 4
    copy_word, left, right = [rng.getrandbits(32) for _ in range(3)]
    p.fill_words(a, words, copy_word)
    p.fill_words(b, 3, left)
    p.fill_words(b + 256, 3, right)
    for name, value in (("src_a", a), ("dst", dst), ("count", words)):
        p.write(dma[name], value)
    for name, value in (("src_a", a if conflict else b), ("src_b", b + 256),
                        ("dst", dst + 512), ("count", 3)):
        p.write(dot[name], value)
    p.write(dma["control"], 1)
    p.write(dot["control"], 1)
    p.settle_job(160)
    p.read(dot["status"], 0x506 if conflict else 2)
    p.read(dot["progress"], 0 if conflict else 3)
    p.read(dma["status"], 2)
    p.read(dma["progress"], words)
    p.read(dst, copy_word)
    p.read(dst + 4 * (words - 1), copy_word)
    if not conflict:
        value = 3 * sum(a * b for a, b in zip(signed_lanes(left), signed_lanes(right)))
        p.read(dst + 512, value & 0xffffffff)


def programs(profile, per_family):
    rng = random.Random(SEED)
    mmio = profile["mmio"]
    mem = {region["name"]: region for region in profile["memory_map"]}
    for family in FAMILIES:
        for index in range(per_family):
            p = Program(f"{family}-{index:02d}", mmio, index)
            base = mem["DMEM"]["base"]
            scratch = mem["scratch"]["base"]
            a = base + 32 * index
            b = base + 1024 + 32 * index
            dst = scratch + 16 * index
            count = 1 + index % 3
            if family.startswith(("dma", "dot4")):
                accelerator = family.startswith("dot4")
                job = mmio["accelerator_base" if accelerator else "dma_base"]
                regs = {key: job + offset for key, offset in mmio["job_offsets"].items()}
                left = [rng.getrandbits(32) for _ in range(count)]
                right = [rng.getrandbits(32) for _ in range(count)]
                cause = 0
                if family.endswith("validation"):
                    cause = 1 + index % 4
                    if cause == 1:
                        count = 0 if index % 8 == 0 else 1025
                    elif cause == 2:
                        a += 1
                    elif cause == 3:
                        a = base + mem["DMEM"]["size"]
                    else:
                        dst = a
                else:
                    for i, value in enumerate(left):
                        p.write(a + 4 * i, value)
                    if accelerator:
                        for i, value in enumerate(right):
                            p.write(b + 4 * i, value)
                p.write(regs["src_a"], a)
                if accelerator:
                    p.write(regs["src_b"], b)
                p.write(regs["dst"], dst)
                p.write(regs["count"], count)
                p.write(regs["control"], 1)
                if not cause:
                    p.settle_job()
                p.read(regs["status"], ((cause << 8) | 6) if cause else 2)
                p.read(regs["progress"], 0 if cause else count)
                if not cause and accelerator:
                    desired = sum(x * y for left_word, right_word in zip(left, right)
                                  for x, y in zip(signed_lanes(left_word), signed_lanes(right_word)))
                    p.read(dst, desired & 0xffffffff)
                elif not cause:
                    for i, value in enumerate(left):
                        p.read(dst + 4 * i, value)
                p.write(regs["control"], 2)
                p.read(regs["status"], 0)
                p.read(regs["progress"], 0)
                p.read(regs["fault_addr"], 0)
            elif family == "mmio_read":
                p.read(mmio["gpio_out"], p.gpio)
                p.read(mmio["gpio_in"], 0)
                p.read(mmio["program_status"], 1)
            elif family == "mmio_fault":
                address, cause = ((mmio["gpio_in"], 7), (mmio["uart_status"], 7),
                                  (mmio["uart_data"], 6), (mmio["dma_base"] + 4, 7))[index % 4]
                p.fault(address, cause)
            elif family == "memory_lanes":
                address = a if index % 2 else dst
                value = rng.getrandbits(32)
                byte = rng.randrange(256)
                lane = index % 4
                p.write(address, value)
                p.write(address + lane, byte, 0)
                lane_mask = 255 << (8 * lane)
                p.read(address, (value & ~lane_mask) | (byte << (8 * lane)))
                p.read(address + lane, byte, 4)
                p.read(address + lane, (byte - 256 if byte > 127 else byte) & 0xffffffff, 0)
            elif family == "memory_fault":
                address, cause = ((a + 1, 4), (dst + 2, 5),
                                  (base + mem["DMEM"]["size"], 6),
                                  (scratch + mem["scratch"]["size"], 7))[index % 4]
                p.fault(address, cause)
            elif family in ("jobs_disjoint", "jobs_conflict"):
                paired_jobs(p, mmio, a, b, dst, index, family == "jobs_conflict", rng)
            elif family == "memory_edges":
                region = mem["scratch" if index & 1 else "DMEM"]
                low = region["base"]
                high = low + region["size"] - 4
                old_low, old_high = rng.getrandbits(32), rng.getrandbits(32)
                half = rng.getrandbits(16)
                p.write(low, old_low)
                p.write(high, old_high)
                p.write(high + 2, half, 1)
                p.read(low, old_low)
                p.read(high, (half << 16) | (old_high & 0xffff))
                p.read(high + 2, half, 5)
                p.read(high + 2, (half - 65536 if half & 32768 else half) & 0xffffffff, 1)
            elif family == "mmio_widths":
                address = (mmio["gpio_out"], mmio["gpio_in"], mmio["uart_status"],
                           mmio["accelerator_base"] + 4)[index % 4]
                kind = (index // 4) % 2
                reading = index < 8
                p.cause, p.fault_addr = (6 if reading else 7), address
                if reading:
                    p.words.extend([*load_value(1, address), imm(3, 3, kind, 1, 0)])
                else:
                    p.write(address, rng.getrandbits(32), kind)
            elif family == "job_register_reset":
                job = mmio["accelerator_base" if index & 1 else "dma_base"]
                registers = tuple(mmio["job_offsets"].values())
                for off in registers:
                    p.read(job + off, 0)
                for off, value in ((8, a), (12, b), (16, dst), (20, 1 + index)):
                    p.write(job + off, value)
                    p.read(job + off, value)
            else:
                address = (0, 0x3ffc, 0x2000010c, 0x2000020c)[index % 4] + ((index // 8) * 4)
                p.fault(address, 6 if index % 8 < 4 else 7)
            p.words.append(EBREAK)
            yield p


def model_predictions(vectors, profile):
    core = module_at("soc_program_core", ROOT / "packages/fault-sim/core.py")
    soc = module_at("soc_program_model", ROOT / "packages/fault-sim/soc.py")
    bus = soc.WordBus(profile)
    expected = []
    for p in vectors:
        bus.reset()
        if p.abort:
            machine = core.Machine(p.words, bus)
            trace = [machine.step() for _ in range(1000)]
            engine = "dma" if p.abort == 1 else "accelerator"
            if machine.halt or bus.jobs[engine]["status"] != 1 or bus.events or bus.accelerator_events:
                raise ValueError(f"{p.name}: functional model did not retain a pending job before reset")
            expected.append({"COMMIT": trace, "UART": [(p.uart,)], "JOB1": p.lifecycle_jobs.get("JOB1", []),
                             "JOB2": p.lifecycle_jobs.get("JOB2", []), "ABORT": [(p.abort,)]})
            continue
        trace, halt = core.run(p.words, bus=bus, max_steps=1024)
        observations = {rd: value for _, _, rd, value, written in trace if written and rd >= 8}
        halt_pc = (len(p.words) - (1 if p.cause == 9 else 2)) * 4
        if observations != p.checks or halt != (p.cause, halt_pc, p.fault_addr):
            raise ValueError(f"{p.name}: test oracle and simulator differ: {observations}, {halt}")
        if bus.output != {"gpio_out": p.gpio, "uart_data": p.uart, "program_status": 1}:
            raise ValueError(f"{p.name}: simulator terminal I/O is incorrect")
        jobs = {}
        for port, events in enumerate((bus.events, bus.accelerator_events), 1):
            jobs[port] = [(int(kind == "write"), address, value if kind == "write" else 0)
                          for kind, address, value in events]
        if p.job_port and bus.jobs["dma" if p.job_port == 1 else "accelerator"]["status"] != 1:
            raise ValueError(f"{p.name}: expected a pending functional job when the CPU faulted")
        expected.append({"COMMIT": trace, "UART": [(p.uart,)],
                         "JOB1": p.lifecycle_jobs.get("JOB1", jobs[1]),
                         "JOB2": p.lifecycle_jobs.get("JOB2", jobs[2]),
                         "FINAL": [(p.cause << 9 | 5, halt_pc, p.fault_addr, p.gpio)]})
    return expected


def compare(raw, vectors, expected):
    results = [{key: [] for key in ref} for ref in expected]
    end = []
    previous = 0
    for line in raw.splitlines():
        if not line.startswith("SOC_"):
            continue
        marker, case, *values = line.split()
        case = int(case)
        kind = marker.removeprefix("SOC_")
        if kind == "END":
            end.append(case)
            continue
        if end or not previous <= case < len(vectors):
            raise ValueError(f"out-of-order RTL output: {line}")
        previous = case
        if kind == "JOB":
            kind += str(int(values.pop(0), 16))
        if kind not in results[case]:
            raise ValueError(f"unexpected RTL observation: {line}")
        results[case][kind].append(tuple(int(value, 16) for value in values))
    if end != [len(vectors)] or "Fatal:" in raw:
        raise ValueError(f"incomplete SoC RTL run: {end}")
    for variant, ref, got in zip(vectors, expected, results):
        for key in ref:
            expected = ref[key]
            if variant.abort and key in {"COMMIT", f"JOB{variant.abort}"}:
                if not 0 < len(got[key]) < len(expected):
                    raise ValueError(f"{variant.name} did not abort a partially executed {key}")
                expected = expected[:len(got[key])]
            for index, (a, b) in enumerate(zip_longest(expected, got[key])):
                if a != b:
                    raise ValueError(f"{variant.name} {key} #{index}: simulator {a}, RTL {b}")
    return {key.lower(): sum(len(item.get(key, ())) for item in results)
            for key in sorted({key for item in results for key in item})}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--hardware", type=Path, required=True)
    cli.add_argument("--vivado", type=Path, required=True)
    cli.add_argument("--per-family", type=int, default=16, choices=(4, 16))
    cli.add_argument("--lifecycle", action="store_true", help="run ownership, reset and recovery controls")
    args = cli.parse_args()
    profile, lock = load_profile("fv1-asic-core")
    prefix = "k2-soc-lifecycle" if args.lifecycle else "k2-soc-programs"
    folder = ROOT / "evidence" / (datetime.now(timezone.utc).strftime(f"{prefix}-%Y%m%dT%H%M%SZ-") + uuid4().hex[:8])
    folder.mkdir()
    work = folder / "rtl"
    work.mkdir()
    vectors = list(job_lifecycle_cases(profile, Program) if args.lifecycle else programs(profile, args.per_family))
    if args.lifecycle:
        (work / "lifecycle_mode.txt").write_text("".join(f"{p.abort}\n" for p in vectors),
                                                 encoding="ascii", newline="\n")
    if len({tuple(item.words) for item in vectors}) != len(vectors):
        raise ValueError("SoC suite reuses an executable sequence")
    uart = module_at("soc_program_uart", ROOT / "packages/fault-sdk/uart_boot.py")
    packets = [uart.encode_packet(b"".join(word.to_bytes(4, "little") for word in p.words), profile) for p in vectors]
    all_bytes = b"".join(packets)
    (work / "packets.hex").write_text("".join(f"{b:02x}\n" for b in all_bytes), encoding="ascii", newline="\n")
    (work / "packet_sizes.txt").write_text(
        f"{len(vectors)} {len(all_bytes)}\n" + "".join(f"{len(packet)}\n" for packet in packets),
        encoding="ascii", newline="\n",
    )
    result = {"run_id": folder.name, "exit": 1, "hardware_commit": profile["hardware_commit"],
              "contract_sha256": lock["contract_sha256"], "uart_clks": 16}
    if args.lifecycle:
        result["directed_cases"] = [p.name for p in vectors]
    else:
        result.update(seed=SEED, cases_by_family=Counter(p.name.rsplit("-", 1)[0] for p in vectors))
    try:
        expected = model_predictions(vectors, profile)
        (folder / "sim.json").write_text(json.dumps([
            {"case": p.name, "code": p.words, "checks": p.checks, "trace": prediction}
            for p, prediction in zip(vectors, expected)
        ]) + "\n", encoding="utf-8", newline="\n")
        source_ids = {}
        for path in sorted([p for p in lock["source_sha256"] if p.startswith("final/design/rtl/")] +
                           ["final/design/macros/model.v"]):
            data = hardware_blob(args.hardware, profile["hardware_commit"], path)
            source_ids[path] = sha(data)
            if path in lock["source_sha256"] and source_ids[path] != lock["source_sha256"][path]:
                raise ValueError(f"RTL source identity mismatch: {path}")
            (work / Path(path).name).write_bytes(data)
        result["rtl_sha256"] = source_ids
        top = "tb_soc_programs"
        bench = ROOT / "tests/rtl" / f"{top}.sv"
        (work / bench.name).write_bytes(bench.read_bytes())
        sources = (Path(__file__).resolve(), bench, ROOT / "tests/soc_lifecycle_cases.py",
                   ROOT / "packages/fault-sim/soc.py", ROOT / "packages/fault-sim/core.py")
        result["software_sha256"] = {p.relative_to(ROOT).as_posix(): sha(p.read_bytes()) for p in sources}
        packages = ["fault_v_pkg.sv", "a_stream_pkg.sv"]
        units = sorted(Path(path).name for path in source_ids if Path(path).name not in packages)
        tool = lambda name: str(args.vivado.resolve() / (name + (".bat" if sys.platform == "win32" else "")))
        wrapper = []
        if args.lifecycle:
            top = "configured_lifecycle"
            wrapper = [f"{top}.sv"]
            (work / wrapper[0]).write_text(
                f"module {top}; tb_soc_programs #(.LIFECYCLE(1)) bench(); endmodule\n", encoding="ascii")
        execute([tool("xvlog"), "--sv", *packages, *units, bench.name, *wrapper], work, "xvlog")
        execute([tool("xelab"), top, "-s", "soc_programs", "--mt", "off"], work, "xelab")
        result["observations"] = compare(execute([tool("xsim"), "soc_programs", "-runall"], work, "xsim"),
                                         vectors, expected)
        result["exit"] = 0
    except (OSError, RuntimeError, ValueError, KeyError) as error:
        result["error"] = str(error)
    result["files_sha256"] = {p.relative_to(folder).as_posix(): sha(p.read_bytes())
                              for p in [*folder.glob("*.json"), *work.iterdir()]
                              if p.is_file() and p.suffix in (".hex", ".txt", ".json", ".stdout", ".stderr")}
    (folder / "receipt.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps({key: value for key, value in result.items()
                      if key not in {"files_sha256", "rtl_sha256"}}, indent=2))
    return result["exit"]


if __name__ == "__main__":
    raise SystemExit(main())
