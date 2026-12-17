"""Compile, run and compare an ASIC UART/C/DMA workload in Python and real SoC RTL."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import sys
from uuid import uuid4

from run_rtl import ROOT, execute, hardware_blob, load_profile, sha
from run_sdk_smoke import module_at


def check_model(payload, symbols, profile):
    sim = module_at("fault_sim_core", ROOT / "packages/fault-sim/core.py")
    model = module_at("fault_sim_soc", ROOT / "packages/fault-sim/soc.py")
    words = [int.from_bytes(payload[i:i + 4], "little") for i in range(0, len(payload), 4)]
    bus = model.WordBus(profile)
    scratch = next(row["base"] for row in profile["memory_map"] if row["name"] == "scratch")
    expected_payload = [0x01020304, 0xff01fe02, 0x12345678, 0x80000001]
    expected_dma = []
    for index, value in enumerate(expected_payload):
        expected_dma.extend([["read", symbols["source"] + 4 * index],
                             ["write", scratch + 4 * index, value]])
    simulated = []
    for _ in range(2):
        bus.reset()
        commits, halt = sim.run(words, bus=bus)
        observable = [[kind, address] if kind == "read" else [kind, address, data]
                      for kind, address, data in bus.events]
        if (halt != (9, symbols["halt"], 0) or observable != expected_dma
                or bus.output != {"gpio_out": 5, "uart_data": ord("D"), "program_status": 1}
                or len(bus.stack_writes) != 1 or bus.stack_writes[0][1] != 3):
            raise ValueError(f"model mismatch: halt={halt}, output={bus.output}, DMA={observable}, stack={bus.stack_writes}")
        if bus.ram[symbols["source"]] != 0 or bus.ram[symbols["ran"]] != 1:
            raise ValueError("firmware did not poison its .data and .bss before reset")
        simulated.append({"retirements": len(commits), "halt": halt, "output": bus.output,
                          "stack_writes": bus.stack_writes, "dma": observable})
    return simulated


def run_rtl(args, work, profile, lock, packet, modeled, result, *, uart_clks=217, run_clks=25000,
            timing_cases=0, sim_timeout=120, waveform=False, gpio_payload=None, verilator_wsl=None, uart_bytes=1, schedule=None, trace_profile=False,
            trace_scratch=False):
    work = work / "rtl"
    work.mkdir()
    (work / "packet.hex").write_text("".join(f"{byte:02x}\n" for byte in packet), encoding="ascii")
    (work / "packet_size.txt").write_text(f"{len(packet)}\n", encoding="ascii")
    gpio_bytes = len(gpio_payload) if gpio_payload is not None else 0
    if trace_scratch and not gpio_bytes:
        raise ValueError("scratch tracing requires GPIO boots")
    if gpio_bytes:
        (work / "gpio_payload.hex").write_text("".join(f"{byte:02x}\n" for byte in gpio_payload), encoding="ascii")
    rtl_keys = sorted(key for key in lock["source_sha256"] if key.startswith("final/design/rtl/"))
    model_key = "final/design/macros/model.v"
    rtl_hashes = {}
    for key in [*rtl_keys, model_key]:
        data = hardware_blob(args.hardware, profile["hardware_commit"], key)
        if key != model_key and sha(data) != lock["source_sha256"][key]:
            raise ValueError(f"RTL identity mismatch: {key}")
        rtl_hashes[key] = sha(data)
        (work / Path(key).name).write_bytes(data)
    result["rtl_sha256"] = rtl_hashes
    bench = ROOT / "tests/rtl/tb_soc_dma.sv"
    bench_source = bench.read_bytes()
    (work / bench.name).write_bytes(bench_source)
    result["rtl_bench_sha256"] = sha(bench_source)
    libs = ["fault_v_pkg.sv", "a_stream_pkg.sv"]
    units = [Path(key).name for key in rtl_keys if Path(key).name not in libs]
    def tool(name):
        return str(args.vivado.resolve() / (f"{name}.bat" if sys.platform == "win32" else name))

    top = "tb_soc_dma"
    wrapper = []
    if (uart_clks, run_clks, timing_cases, gpio_bytes, uart_bytes, schedule is not None, trace_profile) != (217, 25000, 0, 0, 1, False, False):
        top = "configured_soc_bench"
        wrapper = [f"{top}.sv"]
        (work / wrapper[0]).write_text(
            f"module {top};\n"
            f"  tb_soc_dma #(.CLKS({uart_clks:d}), .RUN_CLKS({run_clks:d}), "
            f".TRACE_TIMING({int(bool(timing_cases))}), .TRACE_SCHEDULE({int(schedule is not None)}), "
            f".GPIO_BYTES({gpio_bytes:d}), .UART_BYTES({uart_bytes:d}), .TRACE_SCRATCH({int(trace_scratch)}), "
            f".TRACE_PROFILE({int(trace_profile)})) test();\n"
            "endmodule\n", encoding="ascii",
        )
    sources = [*libs, *units, "model.v", bench.name, *wrapper]
    if verilator_wsl:
        if waveform:
            raise ValueError("the WSL Verilator adapter does not capture a VCD")
        wsl = ["wsl", "-d", verilator_wsl]
        path = execute([*wsl, "--", "wslpath", "-a", work.as_posix()], work, "wslpath").strip()
        command = [*wsl, "--cd", path, "--"]
        result["rtl_tool"] = execute([*command, "verilator", "--version"], work, "verilator-version").strip()
        execute([*command, "verilator", "--binary", "--timing", "-Wno-fatal", "-j", "4", "--top-module",
                 top, *sources], work, "verilator-build", timeout=240)
        output = execute([*command, f"./obj_dir/V{top}"], work, "verilator-run", timeout=sim_timeout)
    else:
        execute([tool("xvlog"), "--sv", *sources], work, "xvlog")
        visibility = ["-debug", "typical"] if waveform else []
        execute([tool("xelab"), top, "-s", "soc_dma", "--mt", "off", *visibility], work, "xelab")
        command = [tool("xsim"), "soc_dma"]
        if waveform:
            scope = f"/{top}" + ("/test" if wrapper else "")
            paths = " ".join(f"{scope}/{signal}" for signal in ("gpio_out", "debug_status", "running", "boot_error"))
            script = work.parent / "capture-vcd.tcl"
            script.write_text(f"open_vcd waveform.vcd\nlog_vcd {{ {paths} }}\nrun all\nclose_vcd\nquit\n",
                              encoding="ascii", newline="\n")
            command.extend(("-tclbatch", "../capture-vcd.tcl"))
        else:
            command.append("-runall")
        output = execute(command, work, "xsim", timeout=sim_timeout)
    if gpio_bytes:
        lines = output.splitlines()
        if trace_scratch:
            masks = [line.split() for line in lines if line.startswith("FV_SCRATCH ")]
            if [row[1] for row in masks] != [str(i) for i in range(len(modeled))]:
                raise ValueError("missing or misordered scratch observations")
            result["rtl_scratch_masks"] = [row[2] for row in masks]
            lines = [line for line in lines if not line.startswith("FV_SCRATCH ")]
        reports = [line for line in lines if line.startswith("FV_GPIO_FEED ")]
        wanted = [f"FV_GPIO_FEED {index} {8 * gpio_bytes}" for index in range(len(modeled))]
        if reports != wanted:
            raise ValueError("RTL did not consume the complete GPIO stream on each boot")
        result["rtl_gpio_bits_per_boot"] = 8 * gpio_bytes
        ranges = [line.split() for line in lines if line.startswith("FV_STACK_RANGE ")]
        if [fields[1] for fields in ranges] != [str(index) for index in range(len(modeled))]:
            raise ValueError("RTL stack range markers missing or out of order")
        result["rtl_stack_ranges"] = [[int(value, 16) for value in fields[2:]] for fields in ranges]
        output = "\n".join(line for line in lines if not line.startswith(("FV_GPIO_FEED ", "FV_STACK_RANGE ")))
    if trace_profile:
        output = "\n".join(line for line in output.splitlines() if not line.startswith(("FV_PROFILE ", "FV_PROFILE_EVENT ")))
    if verilator_wsl:
        output = normalize_verilator_boots(output)
    if schedule is not None:
        observed = [[] for _ in modeled]
        remainder = []
        for line in output.splitlines():
            if line.startswith("FV_SCHEDULE "):
                _, boot, marker = line.split()
                boot = int(boot)
                if not 0 <= boot < len(modeled):
                    raise ValueError("scheduler event boot is out of range")
                observed[boot].append(int(marker))
            else:
                remainder.append(line)
        if any(markers != schedule for markers in observed):
            raise ValueError("RTL scheduler observations differ from FaultSim")
        output = "\n".join(remainder)
    verify_output(output, modeled, result, timing_cases)
    if waveform:
        (work.parent / "waveform.vcd").write_bytes((work / "waveform.vcd").read_bytes())


def verify_output(output, modeled, result, timing_cases):
    if timing_cases:
        measured = [[] for _ in modeled]
        filtered = []
        for line in output.splitlines():
            if line.startswith("FV_TIMING "):
                _, run, marker, cycles = line.split()
                measured[int(run)].append((int(marker), int(cycles)))
            else:
                filtered.append(line)
        times = []
        for run in measured:
            if [marker for marker, _ in run] != [1, 2] * timing_cases:
                raise ValueError("RTL timing markers missing or out of order")
            intervals = [end[1] - start[1] for start, end in zip(run[::2], run[1::2])]
            if any(interval <= 0 for interval in intervals):
                raise ValueError("invalid RTL cycle count")
            times.append(intervals)
        if any(run != times[0] for run in times[1:]):
            raise ValueError("RTL timing changed across identical boots")
        result["kernel_cycles"] = times[0]
        output = "\n".join(filtered)
    result["rtl_observations"] = compare(output, modeled)


def normalize_verilator_boots(output):
    """Attribute early asynchronous records by their checked terminal delimiter."""
    normalized = []
    lines = output.splitlines()
    boot = 0
    crc_seen = False
    for line in lines:
        if line == "FV_BAD_CRC":
            crc_seen = True
        elif line.startswith("FV_FINAL "):
            if int(line.split()[1]) != boot:
                raise ValueError("inconsistent RTL terminal boot delimiter")
            boot += 1
        elif match := re.match(r"(FV_(?:UART|TIMING|SCHEDULE|STACK|DMA_READ|DMA_WRITE|ACC_READ|ACC_WRITE)) (-?\d+) (.+)", line):
            reported = int(match[2])
            if not crc_seen or (reported != boot and (boot, reported) != (0, -1)):
                raise ValueError("asynchronous RTL observation has an inconsistent boot identity")
            line = f"{match[1]} {boot} {match[3]}"
        normalized.append(line)
    return "\n".join(normalized)


def compare(output, modeled):
    records = [line.split() for line in output.splitlines() if line.startswith("FV_")]
    if (records.count(["FV_BAD_CRC"]) != 1 or records.count(["FV_SOC_DONE"]) != 1
            or "Fatal:" in output):
        raise ValueError("missing CRC rejection or clean RTL completion")
    if records[0] != ["FV_BAD_CRC"] or records[-1] != ["FV_SOC_DONE"]:
        raise ValueError("CRC rejection and terminal marker are out of order")
    if any(len(rec) < 3 or rec[1] not in {str(i) for i in range(len(modeled))} or rec[0] not in
           {"FV_UART", "FV_DMA_READ", "FV_DMA_WRITE", "FV_ACC_READ", "FV_ACC_WRITE", "FV_STACK", "FV_FINAL"} for rec in records[1:-1]):
        raise ValueError("unexpected RTL record")
    observations = []
    for index, expected in enumerate(modeled):
        run = [record for record in records if len(record) > 1 and record[1] == str(index)]
        uart = [int(rec[2], 16) for rec in run if rec[0] == "FV_UART"]
        dma = [[rec[0].removeprefix("FV_DMA_").lower(), *(int(value, 16) for value in rec[2:])]
               for rec in run if rec[0] in {"FV_DMA_READ", "FV_DMA_WRITE"}]
        accelerator = [[rec[0].removeprefix("FV_ACC_").lower(), *(int(value, 16) for value in rec[2:])]
                       for rec in run if rec[0] in {"FV_ACC_READ", "FV_ACC_WRITE"}]
        stack = [tuple(int(value, 16) for value in rec[2:]) for rec in run if rec[0] == "FV_STACK"]
        final = [rec for rec in run if rec[0] == "FV_FINAL"]
        stop = expected["halt"]
        state = [stop[0] << 9 | 4 | expected["output"]["program_status"], stop[1], stop[2],
                 expected["output"]["gpio_out"]]
        expected_stack = expected["stack_writes"]
        if (len(final) != 1 or [int(x, 16) for x in final[0][2:6]] != state
                or uart != expected.get("uart", [expected["output"]["uart_data"]]) or dma != expected["dma"]
                or accelerator != expected.get("accelerator", [])):
            raise ValueError(f"RTL terminal or I/O observables mismatch in run {index}")
        if expected_stack is not None and stack != expected_stack:
            difference = next((i for i, pair in enumerate(zip(stack, expected_stack))
                               if pair[0] != pair[1]), min(len(stack), len(expected_stack)))
            raise ValueError(f"RTL stack write mismatch in run {index} at entry {difference}")
        observations.append({"debug_status": state[0], "halt_pc": state[1], "fault_addr": state[2],
                             "gpio": state[3], "uart": uart, "dma": dma, "accelerator": accelerator, "stack_writes": stack,
                             "retirements": int(final[0][6])})
    return observations


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--hardware", required=True, type=Path)
    parser.add_argument("--vivado", required=True, type=Path)
    parser.add_argument("--gcc-prefix", required=True)
    parser.add_argument("--vcd", action="store_true")
    args = parser.parse_args()
    profile, lock = load_profile("fv1-asic-core")
    run_id = datetime.now(timezone.utc).strftime("k1-soc-%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    work = ROOT / "evidence" / run_id
    work.mkdir()
    result = {"run_id": run_id, "target": profile["id"], "hardware_commit": profile["hardware_commit"],
              "contract_sha256": lock["contract_sha256"], "exit": 1, "evidence_level": "SIM",
              "boundary": "ASIC UART pins, CPU, functional SRAM, DMA and I/O"}
    try:
        sdk = module_at("sdk_soc", ROOT / "packages/fault-sdk/build_soc.py")
        uart = module_at("sdk_uart", ROOT / "packages/fault-sdk/uart_boot.py")
        payload, symbols = sdk.build(ROOT, work, execute, args.gcc_prefix, profile)
        packet = uart.encode_packet(payload, profile)
        (work / "uart.bin").write_bytes(packet)
        result.update(firmware_sha256=sha(payload), firmware_bytes=len(payload), packet_sha256=sha(packet))
        modeled = check_model(payload, symbols, profile)
        result["model_observations"] = modeled
        run_rtl(args, work, profile, lock, packet, modeled, result, waveform=args.vcd)
        result.update(exit=0, crc_rejected=True)
    except (AssertionError, KeyError, OSError, RuntimeError, ValueError) as error:
        result["error"] = str(error)
    tracked = (".stdout", ".stderr", ".json", ".elf", ".map", ".bin", ".hex", ".h", ".c", ".S", ".ld", ".txt", ".tcl", ".vcd")
    result["files_sha256"] = {p.relative_to(work).as_posix(): sha(p.read_bytes())
                             for p in sorted([*work.glob("*"), *(work / "rtl").glob("*")])
                             if p.is_file() and p.suffix in tracked and p != work / "rtl/waveform.vcd"}
    sources = [Path(__file__).resolve(), ROOT / "tests/rtl/tb_soc_dma.sv", ROOT / "tests/run_rtl.py",
               ROOT / "packages/fault-sdk/build_soc.py", ROOT / "packages/fault-sdk/uart_boot.py",
               ROOT / "packages/fault-sim/core.py", ROOT / "packages/fault-sim/soc.py",
               ROOT / "packages/fault-sim/bus.py", ROOT / "packages/fault-sim/custom.py"]
    result["software_sha256"] = {p.relative_to(ROOT).as_posix(): sha(p.read_bytes()) for p in sources}
    (work / "receipt.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({key: value for key, value in result.items()
                      if key not in {"files_sha256", "software_sha256", "rtl_sha256"}}, indent=2))
    return result["exit"]


if __name__ == "__main__":
    sys.exit(main())
