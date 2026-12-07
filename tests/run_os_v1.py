"""Run the cooperative scheduler and IPC verification on host C, FaultSim and v1 RTL."""
import argparse
from collections import Counter
from datetime import datetime, timezone
import json
import re
from pathlib import Path
from uuid import uuid4

from run_rtl import ROOT, execute, load_profile, sha
from run_sdk_smoke import module_at
from run_soc_dma import run_rtl

MIXES = {"balanced": (128, 128), "speech_first": (192, 64), "bearing_first": (64, 192)}


def prepare_inference(path, folder):
    receipt = json.loads(path.read_bytes())
    raw = path.with_name("models.json").read_bytes()
    if receipt["exit"] or sha(raw) != receipt["files_sha256"]["models.json"]:
        raise ValueError("training export identity check failed")
    trained = json.loads(raw)
    if trained["format"] != "faultos-engineering-linear/1" or trained["features"] != 8:
        raise ValueError("unsupported runtime model format")

    def words(values):
        if len(values) != 8 or any(type(value) is not int or not -128 <= value < 128 for value in values):
            raise ValueError("runtime vectors must be exactly eight signed INT8 values")
        return [int.from_bytes(bytes(value & 255 for value in values[i:i + 4]), "little") for i in (0, 4)]

    def table(name, data):
        lines.append(f"const uint32_t {name}[][2] = {{")
        for row in data:
            lines.append("    { " + ", ".join(f"{word:#010x}u" for word in words(row)) + " },")
        lines.append("};")

    def vector(ctype, name, data):
        lines.append(f"static const {ctype} {name}[] = {{ " + ", ".join(map(str, data)) + " };")

    lines, definitions, models = [], [], []
    for index, key in enumerate(("speech", "bearing")):
        model = trained["models"][key]
        weights, vectors, bias = model["weights"], model["vectors"], model["bias"]
        classes = len(bias)
        if (not 1 < classes <= 8 or len(weights) != classes or not vectors
                or any(type(base) is not int or abs(base) + 8 * 128 * 128 >= 2**31 for base in bias)):
            raise ValueError("runtime classifier dimensions are inconsistent")
        expected, winners = [], []
        for item in vectors:
            logits = [base + sum(x * w for x, w in zip(item["input"], row, strict=True))
                      for base, row in zip(bias, weights, strict=True)]
            if logits != item["logits"] or logits.index(max(logits)) != item["class"]:
                raise ValueError("frozen tune values do not match independently computed integers")
            expected.extend(logits)
            winners.append(item["class"])
        table(f"input_{index}", [item["input"] for item in vectors])
        table(f"weight_{index}", weights)
        vector("int32_t", f"bias_{index}", bias)
        vector("int32_t", f"expected_{index}", expected)
        vector("uint8_t", f"winner_{index}", winners)
        definitions.append(f"    {{ input_{index}, weight_{index}, bias_{index}, expected_{index}, winner_{index}, "
                           f"{len(vectors)}, {classes} }},")
        models.append(model)
    lines.extend(("static const model_spec models[MODEL_COUNT] = {", *definitions, "};"))
    (folder / "models.h").write_text("\n".join(lines) + "\n", encoding="ascii", newline="\n")
    return models, sha(raw)


def check_inference_transactions(models, limits, symbols, scratch, observed):
    expected = Counter()
    for index, model in enumerate(models):
        vectors = model["vectors"]
        for number in (*range(len(vectors)), *(i % len(vectors) for i in range(limits[index]))):
            x = vectors[number]["input"]
            for category, weight in enumerate(model["weights"]):
                source = symbols[f"input_{index}"] + 8 * number
                coefficient = symbols[f"weight_{index}"] + 8 * category
                for address in (source, coefficient, source + 4, coefficient + 4):
                    expected[("read", address)] += 1
                dot = sum(a * b for a, b in zip(x, weight, strict=True))
                expected[("write", scratch + 4 * index, dot & 0xFFFFFFFF)] += 1
    if expected != Counter(tuple(item) for item in observed):
        raise ValueError("runtime engine traffic differs from the independent tally and dot products")


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--hardware", type=Path, required=True)
    tools = cli.add_mutually_exclusive_group(required=True)
    tools.add_argument("--vivado", type=Path)
    tools.add_argument("--verilator-wsl")
    cli.add_argument("--gcc-prefix", default="riscv64-unknown-elf")
    cli.add_argument("--gcc", default="gcc")
    cli.add_argument("--policy", choices=("round_robin", "priority_aging"), default="round_robin")
    app = cli.add_mutually_exclusive_group()
    app.add_argument("--negative", action="store_true", help="Run directed FaultOS API rejection and recovery checks")
    app.add_argument("--jobs", action="store_true", help="Run the SDK DMA/DOT4 ownership and drain exercise")
    app.add_argument("--inference", type=Path, help="Run two trained models from this model-fit receipt")
    live = cli.add_mutually_exclusive_group()
    live.add_argument("--live-timeout", action="store_true", help="Require an actual busy job during a single RTL poll")
    live.add_argument("--live-error", action="store_true", help="Exercise a real cross-engine RTL job conflict")
    cli.add_argument("--timeout-words", type=int, choices=(160, 192, 224, 256))
    cli.add_argument("--trace-profile", action="store_true", help="Capture cycle-aligned retirement and DOT4 issue events")
    cli.add_argument("--trace-schedule", action="store_true", help="Capture joint ready masks and selected slots")
    cli.add_argument("--mix", choices=MIXES, default="balanced")
    args = cli.parse_args()
    if args.timeout_words is not None and not args.live_timeout:
        cli.error("--timeout-words requires --live-timeout")
    words = args.timeout_words or 256
    rtl_only = args.live_timeout or args.live_error
    if rtl_only and not args.jobs:
        cli.error("--live-timeout and --live-error require --jobs")
    if args.trace_profile and not args.jobs:
        cli.error("--trace-profile requires --jobs for a bounded capture")
    if args.trace_schedule and not args.inference:
        cli.error("--trace-schedule requires --inference")
    if (args.jobs and args.policy != "round_robin") or (not args.inference and args.mix != "balanced"):
        cli.error("the selected policy or mix does not apply to this firmware")
    run_id = datetime.now(timezone.utc).strftime("k4-os-v1-%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    folder = ROOT / "evidence" / run_id
    folder.mkdir()
    profile, lock = load_profile("fv1-asic-core")
    variant = "inference.c" if args.inference else ("jobs.c" if args.jobs else
                                                   ("negative.c" if args.negative else "main.c"))
    source = ROOT / "examples/cooperative-runtime" / variant
    package = ROOT / "packages/fault-os"
    local = ROOT / ".tooling" / run_id
    local.mkdir()
    result = {"run_id": run_id, "exit": 1, "policy": args.policy, "hardware_commit": profile["hardware_commit"],
              "contract_sha256": lock["contract_sha256"], "scope": "Three bounded counter tasks and directed IPC checks."}
    try:
        policy = "-DFV_OS_TEST_POLICY=FV_OS_" + args.policy.upper()
        flags = (policy,)
        if args.live_timeout:
            flags += ("-DFV_OS_LIVE_TIMEOUT", f"-DFV_OS_TIMEOUT_WORDS={words}")
        if args.live_error:
            status = profile["mmio"]["job_status_bits"]
            flags += ("-DFV_OS_LIVE_ERROR", f"-DFV_OS_CONFLICT_STATUS={5 << status['cause_lsb']}u")
        sources = (package / "fault_os.c", package / "fault_os.h")
        if args.jobs or args.inference:
            result["scope"] = "SDK DMA/DOT4 ownership, completion, cancellation drain and stale tickets after reset."
            sources += (package / "fault_os_job.c", package / "fault_os_job.h",
                        ROOT / "packages/fault-sdk/fault_v_job.h")
            if args.inference:
                result["scope"] = "Two trained INT8 classifiers run alone and jointly with a non-AI task."
                models, result["models_sha256"] = prepare_inference(args.inference, folder)
                limits = MIXES[args.mix]
                flags += (f"-DFV_OS_SPEECH_INPUTS={limits[0]}", f"-DFV_OS_BEARING_INPUTS={limits[1]}")
                result["mix"] = args.mix
                if args.trace_schedule:
                    flags += ("-DFV_OS_TRACE_SCHEDULE",)
                sources += (folder / "models.h",)
        else:
            if args.negative:
                checks = re.findall(r"^    CHECK\(([a-z][a-z0-9_]*),", source.read_text(encoding="ascii"), re.MULTILINE)
                if len(set(checks)) != len(checks) or len(checks) < 50:
                    raise ValueError("directed checks must include at least 50 unique identifiers")
                result.update(scope="Directed FaultOS API, lifecycle, quota and guard rejection/recovery checks.",
                              directed_checks=checks)
            executable = local / "native-test.exe"
            execute([args.gcc, "-std=c11", "-O2", "-Wall", "-Wextra", "-Werror", policy, "-I", str(package),
                     str(source), str(package / "fault_os.c"), "-o", str(executable)], folder, "host-build")
            execute([str(executable)], folder, "host-run")
        sdk = module_at("os_sdk", ROOT / "packages/fault-sdk/build_soc.py")
        uart = module_at("os_uart", ROOT / "packages/fault-sdk/uart_boot.py")
        pack = module_at("os_pack", ROOT / "packages/fault-sdk/firmware.py")
        core = module_at("os_core", ROOT / "packages/fault-sim/core.py")
        soc = module_at("os_soc", ROOT / "packages/fault-sim/soc.py")
        rom, symbols = sdk.build(ROOT, folder, execute, args.gcc_prefix, profile, application=source,
                                 extra_sources=sources,
                                 compiler_runtime=True, cflags=flags)
        firmware = pack.pack((folder / "firmware.elf").read_bytes(), profile, lock)
        (folder / "firmware.fvp").write_bytes(firmware)
        manifest, package_rom = pack.inspect(firmware, profile, lock)
        if rom != package_rom:
            raise ValueError("packed OS IMEM does not match the linked image")
        schedule = [] if args.trace_schedule else None

        class ScheduleBus(soc.WordBus):
            def write(self, addr, value, size=4):
                super().write(addr, value, size)
                if addr == self.mmio["gpio_out"] and (4 <= value <= 6 or 8 <= value <= 15):
                    schedule.append(value)

        bus = ScheduleBus(profile) if args.trace_schedule else soc.WordBus(profile)
        trace = []
        halt = (9, symbols["halt"], 0)
        if not rtl_only:
            trace, halt = core.run([int.from_bytes(rom[i:i + 4], "little") for i in range(0, len(rom), 4)],
                                   bus=bus, max_steps=2_000_000 if args.inference else 500000)
        uart_character = "I" if args.inference else ("J" if args.jobs else ("N" if args.negative else "O"))
        output = {"gpio_out": 7, "uart_data": ord(uart_character), "program_status": 1}
        dma, accelerator = [], []
        sim_dma = [list(item if item[0] == "write" else item[:2]) for item in bus.events]
        sim_accel = [list(item if item[0] == "write" else item[:2]) for item in bus.accelerator_events]
        scratch = next(row["base"] for row in profile["memory_map"] if row["name"] == "scratch")
        if args.jobs:
            a, b = symbols["left"], symbols["right"]
            for base in (scratch, scratch + 16):
                dma.extend([["read", a], ["write", base, 0x01020304],
                            ["read", a + 4], ["write", base + 4, 0xFF01FE02]])
            if rtl_only:
                for offset in range(0, 4 * (words if args.live_timeout else 256), 4):
                    dma.extend([["read", scratch + 0x400 + offset], ["write", scratch + 0x800 + offset, 0x01020304]])
            if args.live_timeout:
                result["scope"] += " RTL-only single-poll timeout followed by original-ticket cancellation and recovery."
                result["live_timeout_words_per_boot"] = words
            destinations = [scratch + 32, scratch + 36]
            if args.live_error:
                result["scope"] += " RTL-only cross-engine conflict, error delivery and successful resubmission."
                result["live_conflict_cause"] = 5
                destinations.append(scratch + 40)
            for destination in destinations:
                accelerator.extend([["read", a], ["read", b], ["read", a + 4], ["read", b + 4],
                                    ["write", destination, 10]])
        elif args.inference:
            check_inference_transactions(models, limits, symbols, scratch, sim_accel)
            accelerator = sim_accel
            result.update(standalone_inputs=[len(model["vectors"]) for model in models],
                          joint_inputs_per_model=limits, checked_non_ai_dispatches=1024,
                          independently_checked_dot_jobs=len(accelerator) // 5)
        elif not args.negative:
            result["checked_dispatches_per_boot"] = 1152
        if not rtl_only and (halt != (9, symbols["halt"], 0) or bus.output != output
                                      or sim_dma != dma or sim_accel != accelerator):
            raise ValueError(f"cooperative scheduler firmware failed FaultSim: {halt} {bus.output}")
        stack = [(address & ~3, value << (8 * (address & 3))) for address, value in bus.stack_writes]
        result.update(sim_retires=len(trace) if trace else None,
                      stack_write_depth=symbols["__stack_top"] - min(address for address, _ in stack) if stack else None,
                      firmware_sha256=sha(rom), package_sha256=sha(firmware),
                      elf_sections={item["name"]: item["size"] for item in manifest["segments"]})
        modeled = {"halt": halt, "output": output, "dma": dma, "accelerator": accelerator,
                   "stack_writes": None if args.jobs or args.inference else stack}
        run_rtl(args, folder, profile, lock, uart.encode_packet(rom, profile), [modeled] * 2, result,
                uart_clks=16, run_clks=100000 if rtl_only else 20 * len(trace), timing_cases=0 if args.negative else 1, sim_timeout=480,
                verilator_wsl=args.verilator_wsl, schedule=schedule, trace_profile=args.trace_profile)
        if schedule is not None:
            (folder / "faultsim-schedule.json").write_text(json.dumps(schedule) + "\n", encoding="ascii")
            result["scheduler_trace"] = {"dispatches_per_boot": len(schedule) // 2, "trace_boots": 2}
        for boot in result["rtl_observations"]:
            writes = boot.pop("stack_writes")
            boot.update(stack_writes=len(writes), stack_writes_sha256=sha(json.dumps(writes).encode("ascii")))
            if not (args.jobs or args.inference) and boot["retirements"] != len(trace):
                raise ValueError("RTL retirement count differs from FaultSim")
        result["exit"] = 0
    except (OSError, RuntimeError, ValueError, KeyError) as error:
        result["error"] = str(error)
    suffixes = (".stdout", ".stderr", ".json", ".elf", ".map", ".bin", ".fvp", ".hex", ".c", ".h", ".S", ".ld", ".txt")
    result["files_sha256"] = {path.relative_to(folder).as_posix(): sha(path.read_bytes())
                              for path in [*folder.glob("*"), *(folder / "rtl").glob("*")]
                              if path.is_file() and path.suffix in suffixes}
    (folder / "receipt.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps({key: value for key, value in result.items()
                      if key not in ("files_sha256", "rtl_sha256", "rtl_observations")}))
    return result["exit"]


if __name__ == "__main__":
    raise SystemExit(main())
