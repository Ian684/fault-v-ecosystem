"""Measure scalar and packed FaultNN kernels on the same pinned ASIC RTL."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import random
from uuid import uuid4

from run_nn_scalar import limit, round_ratio
from run_rtl import ROOT, execute, load_profile, sha
from run_sdk_smoke import module_at
from run_soc_dma import run_rtl


SEED = 0xFA01125
BASE_VECTORS = ROOT / "evidence/v1-custom-20261203T092031Z-37bb55f1/fv1-asic-core/vectors.txt"
CASES = [
    ("DOT", 3, 1, 3, 1, 1, False),
    ("DOT", 16, 1, 16, 1, 1, False),
    ("DOT", 37, 1, 37, 1, 1, False),
    ("DENSE", 5, 1, 5, 2, 1, False),
    ("DENSE", 12, 1, 12, 3, 1, False),
    ("DENSE", 23, 1, 23, 4, 1, False),
    ("CONV", 5, 3, 2, 2, 1, True),
    ("CONV", 8, 4, 3, 2, 2, False),
    ("CONV", 9, 9, 3, 3, 1, True),
]


def sdk_assertions(profile):
    vectors = {index: [] for index in range(len(profile["isa"]["custom"]))}
    for line in BASE_VECTORS.read_text(encoding="ascii").splitlines():
        ordinal, *values = line.split()
        vectors[int(ordinal)].append(values)
    lines = ["#ifdef FAULT_NN_V1_PACKED", "static int check_sdk_isa(void)", "{"]
    for index, op in enumerate(profile["isa"]["custom"]):
        for left, right, old, output in vectors[index][-2:]:
            args = (old, left, right) if op["old_rd"] else (left, right)
            words = ", ".join(f"0x{item}u" for item in args)
            lines.append(f"    if ((uint32_t)fv_isa_{op['name'].lower()}({words}) != 0x{output}u)")
            lines.append("        return 0;")
    lines.extend(("    return 1;", "}", "#endif"))
    return "\n".join(lines) + "\n"


def write_inputs(path, profile):
    rng = random.Random(SEED)
    input_values = [rng.randrange(-128, 128) for _ in range(81)]
    weights = [rng.randrange(-128, 128) for _ in range(92)]
    bias = [-49, 31, -87, 22]
    multiplier, shift, zero = 11, 11, -3

    def apply_q(x):
        return limit(round_ratio(limit(x, 32) * multiplier, 2 ** shift) + zero, 8)

    def array(name, values, dtype):
        return f"static const {dtype} {name}[] = {{{', '.join(map(str, values))}}};\n"

    vectors = (array("input_values", input_values, "int8_t") + array("weights", weights, "int8_t")
               + array("bias", bias, "int32_t")
               + f"static const fv_nn_q8 q = {{{multiplier}, {shift}, {zero}}};\n")
    vectors += "static const bench_case cases[] = {\n"
    for kind, frames, channels, taps, filters, stride, causal in CASES:
        signal = input_values[:frames * channels]
        width = taps * channels
        dot, expected = 0, []
        if kind == "DOT":
            dot = limit(sum(a * b for a, b in zip(signal, weights)) + bias[0], 32)
        else:
            if causal:
                signal = [0] * ((taps - 1) * channels) + signal
            for i in range(0, len(signal) - width + 1, stride * channels):
                for f in range(filters):
                    row, patch = weights[f * width:(f + 1) * width], signal[i:i + width]
                    expected.append(apply_q(bias[f] + sum(a * b for a, b in zip(row, patch))))
        fields = (kind, frames, channels, taps, filters, stride, int(causal), len(expected), dot)
        vectors += "    {" + ", ".join(map(str, fields)) + ", {" + ", ".join(map(str, expected or [0])) + "}},\n"
    path.write_text(vectors + "};\n" + sdk_assertions(profile), encoding="ascii", newline="\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--hardware", required=True, type=Path)
    parser.add_argument("--vivado", required=True, type=Path)
    parser.add_argument("--gcc-prefix", default="riscv64-unknown-elf")
    args = parser.parse_args()
    profile, lock = load_profile("fv1-asic-core")
    sdk = module_at("bench_sdk", ROOT / "packages/fault-sdk/build_soc.py")
    uart = module_at("bench_uart", ROOT / "packages/fault-sdk/uart_boot.py")
    sim = module_at("bench_core", ROOT / "packages/fault-sim/core.py")
    soc = module_at("bench_soc", ROOT / "packages/fault-sim/soc.py")
    run_id = datetime.now(timezone.utc).strftime("k2-nn-bench-%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    folder = ROOT / "evidence" / run_id
    folder.mkdir()
    vectors = folder / "bench_vectors.h"
    write_inputs(vectors, profile)
    report = {"run_id": run_id, "exit": 1, "scope": "RTL cycles between GPIO marker transitions.",
              "hardware_commit": profile["hardware_commit"], "contract_sha256": lock["contract_sha256"],
              "uart_clks_per_bit": 16, "program_budget_clks": 1_800_000, "seed": SEED, "case_order": CASES,
              "sdk_reference_vectors_sha256": sha(BASE_VECTORS.read_bytes()), "modes": {}}
    for mode, options in (("scalar", ()), ("packed", ("-DFAULT_NN_V1_PACKED",))):
        work = folder / mode
        work.mkdir()
        result = report["modes"][mode] = {"exit": 1}
        try:
            sources = [vectors, ROOT / "packages/fault-sdk/fault_v_isa.h",
                       *(ROOT / "packages/fault-nn" / name for name in ("fault_nn.c", "fault_nn.h"))]
            rom, symbols = sdk.build(ROOT, work, execute, args.gcc_prefix, profile,
                                     application=ROOT / "examples/nn-bench/main.c",
                                     extra_sources=sources, compiler_runtime=True, cflags=options)
            words = [int.from_bytes(rom[i:i + 4], "little") for i in range(0, len(rom), 4)]
            bus = soc.WordBus(profile)
            commits, halt = sim.run(words, bus=bus, max_steps=300000)
            output = {"uart_data": ord("B"), "gpio_out": 6, "program_status": 1}
            if halt != (9, symbols["halt"], 0) or bus.output != output or bus.events:
                raise ValueError(f"simulated {mode} output or halt differs: {bus.output}, {halt}")
            result.update(firmware_bytes=len(rom), firmware_sha256=sha(rom), model_retires=len(commits))
            expectation = {"halt": halt, "output": output, "dma": [], "stack_writes": bus.stack_writes}
            run_rtl(args, work, profile, lock, uart.encode_packet(rom, profile), [expectation] * 2,
                    result, uart_clks=report["uart_clks_per_bit"], run_clks=report["program_budget_clks"],
                    timing_cases=len(CASES))
            result["exit"] = 0
        except (ValueError, OSError, RuntimeError, KeyError) as error:
            result["error"] = str(error)
    if all(item["exit"] == 0 for item in report["modes"].values()):
        report["exit"] = 0
        scalar, packed = (report["modes"][key]["kernel_cycles"] for key in ("scalar", "packed"))
        report["cycle_rows"] = [{"shape": shape, "scalar_cycles": base, "packed_cycles": fast}
                                for shape, base, fast in zip(CASES, scalar, packed)]
    tracked = {".h", ".c", ".S", ".ld", ".json", ".stdout", ".stderr", ".hex", ".txt", ".elf", ".bin", ".map"}
    report["files_sha256"] = {path.relative_to(folder).as_posix(): sha(path.read_bytes())
                              for path in folder.rglob("*") if path.is_file() and path.suffix in tracked
                              and "xsim.dir" not in path.parts}
    (folder / "receipt.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps({"run_id": run_id, "exit": report["exit"], "cycle_rows": report.get("cycle_rows"),
                      "errors": {mode: item.get("error") for mode, item in report["modes"].items()}}, indent=2))
    return report["exit"]


if __name__ == "__main__":
    raise SystemExit(main())
