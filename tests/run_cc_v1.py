"""Build a lowered ONNX graph as a real v1 package and run it on pinned ASIC RTL."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import random
import sys
from uuid import uuid4

import numpy as np
import onnx
from onnx.reference import ReferenceEvaluator

from run_rtl import ROOT, execute, load_profile, sha
from run_sdk_smoke import module_at
from run_soc_dma import run_rtl


def make_application(ir, model, path, directed=None):
    width = ir["tensors"][ir["input"]]["shape"][1]
    rng = random.Random(0xFACC01)
    features = [0] * width
    samples = [features, rng.choices(range(-128, 128), k=width)]
    if any(node["op"] == "QLinearMatMul" for node in ir["nodes"]):
        samples.append([(1, 3, -1, -3)[i % 4] for i in range(width)])
    if directed is None:
        evaluator = ReferenceEvaluator(onnx.load_model(model, load_external_data=False))
        expected = [[int(x) for result in evaluator.run(None, {ir["input"]: np.array([sample], dtype=np.int8)})
                     for x in result.ravel()] for sample in samples]
    else:
        samples = [case["input"] for case in directed]
        expected = [case["output"] for case in directed]
        output_count = ir["lowering"]["output_elements"]
        if (not samples or any(len(row) != width or any(type(x) is not int or not -128 <= x <= 127 for x in row)
                               for row in samples)
                or any(len(row) != output_count or any(type(x) is not int or not -(2**31) <= x < 2**31 for x in row)
                       for row in expected)):
            raise ValueError("directed fixtures do not match the graph's input and output")
    count = len(expected[0])
    rows = lambda vectors: ",\n    ".join("{" + ", ".join(map(str, row)) + "}" for row in vectors)
    source = f"""#include "fault_nn.h"
#include "mmio.h"

fv_nn_status fv_model_run(const int8_t *features, int64_t *output, size_t capacity);
static const int8_t inputs[{len(samples)}][{width}] = {{
    {rows(samples)}
}};
static const int32_t expected[{len(samples)}][{count}] = {{
    {rows(expected)}
}};

int main(void)
{{
    int64_t values[{count}];
    for (size_t row = 0; row < {len(samples)}; ++row) {{
        REG32(GPIO_OUT) = 1;
        fv_nn_status status = fv_model_run(inputs[row], values, {count});
        REG32(GPIO_OUT) = 2;
        if (status != FV_NN_OK)
            return 2;
        for (size_t i = 0; i < {count}; ++i)
            if (values[i] != expected[row][i])
                return 3;
    }}
    REG32(GPIO_OUT) = 7;
    REG32(UART_DATA) = 'C';
    return 1;
}}
"""
    path.write_text(source, newline="\n", encoding="ascii")
    return count * len(samples), len(samples)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("model", type=Path)
    cli.add_argument("--hardware", type=Path)
    cli.add_argument("--vivado", type=Path)
    cli.add_argument("--sim-only", action="store_true")
    cli.add_argument("--gcc-prefix", default="riscv64-unknown-elf")
    cli.add_argument("--storage", choices=("sequential", "reuse"), default="reuse")
    cli.add_argument("--keep-dead-nodes", action="store_true")
    cli.add_argument("--fold-zero-bias", action="store_true")
    cli.add_argument("--directed", type=Path, help="Independent input/output vectors replacing the ONNX oracle")
    args = cli.parse_args()
    if not args.sim_only and (args.hardware is None or args.vivado is None):
        cli.error("--hardware and --vivado are required for RTL verification")
    model = args.model.resolve()
    profile, lock = load_profile("fv1-asic-core")
    run_id = datetime.now(timezone.utc).strftime("k3-cc-v1-%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    folder = ROOT / "evidence" / run_id
    folder.mkdir()
    application = folder / "app"
    application.mkdir()
    result = {"run_id": run_id, "exit": 1, "hardware_commit": profile["hardware_commit"],
              "contract_sha256": lock["contract_sha256"], "model_sha256": sha(model.read_bytes()),
              "verification_scope": "FaultSim" if args.sim_only else "FaultSim and ASIC RTL"}
    try:
        command = [sys.executable, "-B", str(ROOT / "fv.py"), "cc", "lower", str(model),
                   "--target", "fv1-asic-core", "--storage", args.storage, "--output", str(folder / "lowered.c")]
        if args.keep_dead_nodes:
            command.append("--keep-dead-nodes")
        if args.fold_zero_bias:
            command.append("--fold-zero-bias")
        ir = json.loads(execute(command, folder, "lower"))
        main_src = folder / "main.c"
        directed = None
        if args.directed:
            raw = args.directed.read_bytes()
            (folder / "directed.json").write_bytes(raw)
            directed = json.loads(raw)
        comparisons, samples = make_application(ir, model, main_src, directed)
        sdk = module_at("cc_sdk", ROOT / "packages/fault-sdk/build_soc.py")
        uart = module_at("cc_uart", ROOT / "packages/fault-sdk/uart_boot.py")
        packager = module_at("cc_package", ROOT / "packages/fault-sdk/firmware.py")
        core = module_at("cc_core", ROOT / "packages/fault-sim/core.py")
        soc = module_at("cc_soc", ROOT / "packages/fault-sim/soc.py")
        sources = (folder / "lowered.c", ROOT / "packages/fault-nn/fault_nn.c",
                   ROOT / "packages/fault-nn/fault_nn.h")
        rom, symbols = sdk.build(ROOT, application, execute, args.gcc_prefix, profile,
                                 application=main_src, extra_sources=sources, compiler_runtime=True)
        firmware = packager.pack((application / "firmware.elf").read_bytes(), profile, lock)
        (application / "firmware.fvp").write_bytes(firmware)
        manifest, package_rom = packager.inspect(firmware, profile, lock)
        if rom != package_rom:
            raise ValueError("packaged IMEM differs from linked IMEM")
        bus = soc.WordBus(profile)
        trace, halt = core.run([int.from_bytes(rom[i:i + 4], "little") for i in range(0, len(rom), 4)],
                               bus=bus, max_steps=100000)
        output = {"gpio_out": 7, "uart_data": ord("C"), "program_status": 1}
        if halt != (9, symbols["halt"], 0) or bus.output != output or bus.events or bus.accelerator_events:
            raise ValueError(f"FaultCC firmware failed expected values: {halt} {bus.output}")
        result.update(compare_scalar_outputs_per_boot=comparisons, sim_retires=len(trace),
                      firmware_sha256=sha(rom), package_sha256=sha(firmware), lowering=ir["lowering"],
                      elf_sections={item["name"]: item["size"] for item in manifest["segments"]},
                      stack_write_depth=symbols["__stack_top"] - min(address for address, _ in bus.stack_writes))
        if not args.sim_only:
            run_rtl(args, application, profile, lock, uart.encode_packet(rom, profile),
                    [{"halt": halt, "output": output, "dma": [], "stack_writes": bus.stack_writes}] * 2,
                    result, uart_clks=16, run_clks=400000, timing_cases=samples)
        result["exit"] = 0
    except (OSError, RuntimeError, ValueError, KeyError) as error:
        result["error"] = str(error)
    paths = [*folder.glob("*"), *application.glob("*"), *(application / "rtl").glob("*")]
    result["files_sha256"] = {
        p.relative_to(folder).as_posix(): sha(p.read_bytes()) for p in paths
        if p.is_file() and p.suffix in {".c", ".h", ".ld", ".S", ".json", ".elf", ".bin",
                                         ".fvp", ".stdout", ".stderr", ".map", ".txt", ".hex"}
    }
    (folder / "receipt.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps({key: value for key, value in result.items()
                      if key not in {"files_sha256", "rtl_sha256", "rtl_observations"}}, indent=2))
    return result["exit"]


if __name__ == "__main__":
    raise SystemExit(main())
