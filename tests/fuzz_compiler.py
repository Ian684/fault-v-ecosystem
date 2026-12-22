"""Random models through the whole FaultCC path, compared with references that share no code with it.

head  ONNX opset 13 integer classifier graphs (MatMulInteger, QLinearMatMul, Add, ArgMax) through importer.py and
      lower_c.py with random storage and pass options. Reference: the ONNX operator formulas in numpy, which must
      agree with the ONNX reference evaluator on every input where that evaluator does not wrap.
conv  Three-layer causal INT8 Conv1D networks of random shape through native.py, buffered and streaming heads.
      Reference: packages/fault-lab/int8_reference.py, written from the numeric contract.
engine  The same kind of networks for the DOT4 streaming engine (cc lower --engine, fault_nn_v1.c), with the same
      reference. The number of engine jobs must be the number of windows that start on a word.

Every model is compiled for the host with AddressSanitizer and UndefinedBehaviorSanitizer and run on several inputs.
A part of them is also built by the SDK as v1 firmware and executed in FaultSim, the engine networks with its clock:
there the CPU must not touch what a running job owns. Then known faults are put into the
generated C; the run fails unless each of them is caught.

  wsl -d Ubuntu-D -u anton --cd /mnt/e/Codex/fault-v-ecosystem --exec python3 -B tests/fuzz_compiler.py [--seed N]
"""
import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from datetime import datetime, timezone
import json
from pathlib import Path
import random
import re
import subprocess
import sys
import tempfile
from uuid import uuid4

import numpy as np
import onnx
from onnx import TensorProto, helper, numpy_helper
from onnx.reference import ReferenceEvaluator

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests"), *(str(ROOT / "packages" / name) for name in ("fault-cc", "fault-lab", "fault-sim"))]
import importer  # noqa: E402
import int8_reference as ref  # noqa: E402
import lower_c  # noqa: E402
import native  # noqa: E402
from run_rtl import execute, load_profile, sha  # noqa: E402
from run_sdk_smoke import module_at  # noqa: E402

build_soc = module_at("fuzz_sdk", ROOT / "packages/fault-sdk/build_soc.py")
soc = module_at("fuzz_soc", ROOT / "packages/fault-sim/soc.py")
core = module_at("fuzz_core", ROOT / "packages/fault-sim/core.py")
timed = module_at("fuzz_timed", ROOT / "packages/fault-sim/v1_timed.py")

SANITIZE = ["-fsanitize=address,undefined", "-fno-sanitize-recover=all"]
STRICT = ["-Wall", "-Wextra", "-Werror"]
FAULT_NN = ROOT / "packages/fault-nn"
HOST_V1 = ROOT / "tests/host_v1"    # the custom instructions and the engine on the host
STEPS = 20_000_000       # FaultSim instruction budget of one firmware run
# Faults for the self-test: (family, name, pattern in the generated C, replacement)
FAULTS = [
    ("head", "ties away from zero", r"remainder == half && \(rounded & 1u\)", "remainder == half"),
    ("head", "lower clamp at -127", r"result < -128 \? -128", "result < -127 ? -127"),
    ("head", "upper clamp at 126", r"result > 127 \? 127", "result > 126 ? 126"),
    ("head", "no Add", r"\[i\] \+ (tensor_\d+)\[i\];", r"[i] + 0 * \1[i];"),
    ("head", "all tensors share one place", r"workspace \+ \d+;", "workspace + 0;"),
    ("conv", "first ring part dropped", r"if \(prefix\)", "if (0)"),
    ("conv", "one frame late", r"\+ cursor\[j \+ 1\] \* layer->out", "+ 0 * layer->out"),
    ("conv", "no ReLU", r"return value > 0 \? value : 0;", "return value;"),
    ("conv", "hidden bias lost", r"int32_t sum = fc1_bias\[unit\];", "int32_t sum = 0;"),
    ("conv", "stride phase kept", r"phase\[j\] = 0;", "phase[j] = 1 % layer->stride;"),
    ("engine", "samples not repeated", r"repeat\(samples \+ slot0, HOP, TAPS0\);", ";"),
    ("engine", "frames repeated one frame too near", r"TAPS1 \* LANES1\);\n", "(TAPS1 - 1) * LANES1);\n"),
    ("engine", "window ends one frame early", r"&layers\[2\], second \+ slot2", "&layers[2], second + (slot2 ? slot2 - LANES2 : 0)"),
    ("engine", "no ReLU", r"(conv\d_weight, .*), 0 \}", r"\1, -128 }"),
    ("engine", "a final window inside the ring starts at 0", r"!slot3", "1"),
    ("engine", "shorter first block of a hidden unit", r"weight, newer\)", "weight, newer - 1)"),
]


def tensor(name, values, dtype):
    return numpy_helper.from_array(np.array(values, dtype=dtype), name)


def random_head(rng, index):
    """A legal classifier graph: 0 to 3 requantized stages, split biases, dead branches and any set of outputs."""
    width = size = rng.choice((1, 2, 3, 5, 8, 13, 24, 40))
    constants = [tensor("zero", 0, np.int8)]
    nodes, produced, source = [], [], "features"

    def weights(rows, cols):
        limit = rng.choice((1, 8, 40, 127))                      # 1 gives many ArgMax ties, 127 saturation
        return [[rng.randint(-limit - (limit == 127), limit) for _ in range(cols)] for _ in range(rows)]
    for stage in range(rng.choice((0, 1, 1, 2, 3))):
        cols, shift = rng.randint(1, 9), rng.choice((0, 1, 2, 3, 5, 8, 12, 24))
        a, b = rng.randint(-8, 0), rng.randint(-8, 0)
        for name, exponent in (("a", a), ("b", b), ("y", a + b + shift)):
            constants.append(tensor(f"{name}{stage}", 2.0 ** exponent, np.float32))
        constants.append(tensor(f"q{stage}", weights(size, cols), np.int8))
        nodes.append(helper.make_node("QLinearMatMul", [source, f"a{stage}", "zero", f"q{stage}", f"b{stage}", "zero",
                                                        f"y{stage}", "zero"], [f"act{stage}"]))
        source, size = f"act{stage}", cols
        produced.append((source, TensorProto.INT8, cols))
    final = source
    if source == "features" or rng.random() < .8:
        cols = rng.randint(1, 10)
        constants.append(tensor("w", weights(size, cols), np.int8))
        nodes.append(helper.make_node("MatMulInteger", [source, "w"], ["acc0"]))
        final, size = "acc0", cols
        produced.append((final, TensorProto.INT32, cols))
        for step in range(rng.randint(0, 4)):
            reach = rng.choice((0, 50, 1 << 20, (1 << 31) - 1 - 128 * 128 * 41 * 5 >> 3))
            shape = (1, cols) if rng.random() < .3 else (cols,)
            constants.append(tensor(f"b_{step}", np.reshape([rng.randint(-reach, reach) for _ in range(cols)], shape), np.int32))
            nodes.append(helper.make_node("Add", [final, f"b_{step}"], [f"acc{step + 1}"]))
            final = f"acc{step + 1}"
            produced.append((final, TensorProto.INT32, cols))
        if rng.random() < .5:
            constants.append(tensor("dead", [1] * cols, np.int32))
            nodes.append(helper.make_node("Add", ["acc0", "dead"], ["unused"]))
    outputs = [item for item in produced if item[0] == final or rng.random() < .3]
    infos = [helper.make_tensor_value_info(name, kind, [1, count]) for name, kind, count in outputs]
    if rng.random() < .8:
        keep = rng.randint(0, 1)
        nodes.append(helper.make_node("ArgMax", [final], ["class"], axis=1, keepdims=keep))
        infos.append(helper.make_tensor_value_info("class", TensorProto.INT64, [1, 1] if keep else [1]))
        if len(infos) > 1 and rng.random() < .5:
            infos = infos[-1:]
    rng.shuffle(infos)
    graph = helper.make_graph(nodes, f"fuzz_{index}", [helper.make_tensor_value_info("features", TensorProto.INT8, [1, width])],
                              infos, constants)
    model = helper.make_model(graph, ir_version=9, opset_imports=[helper.make_opsetid("", 13)])
    onnx.checker.check_model(model)
    return model


def head_reference(model, vector):
    """Outputs by the ONNX operator definitions, and whether a QLinearMatMul saturated.

    onnx 1.20.1 wraps instead of saturating (see run_cc_pass_audit.saturates), so it is a second opinion only otherwise.
    """
    values = {item.name: numpy_helper.to_array(item) for item in model.graph.initializer}
    values["features"], saturated = np.array([vector], dtype=np.int8), False
    for node in model.graph.node:
        x = values[node.input[0]].astype(np.int64)
        if node.op_type == "QLinearMatMul":
            _, sa, _, w, sb, _, sy, _ = (values[name] for name in node.input)
            exact = np.rint((x @ w.astype(np.int64)) * (float(sa) * float(sb) / float(sy)))
            result = np.clip(exact, -128, 127)
            saturated |= bool((exact != result).any())
        elif node.op_type == "MatMulInteger":
            result = x @ values[node.input[1]].astype(np.int64)
        elif node.op_type == "Add":
            result = x + values[node.input[1]].astype(np.int64)
        else:
            result = np.argmax(x, axis=1)
        values[node.output[0]] = result
    outputs = [values[item.name].astype(np.int64).flatten().tolist() for item in model.graph.output]
    if not saturated:
        second = ReferenceEvaluator(model).run(None, {"features": np.array([vector], dtype=np.int8)})
        if [item.astype(np.int64).flatten().tolist() for item in second] != outputs:
            raise ValueError("the numpy formulas disagree with the ONNX reference evaluator")
    return outputs, saturated


def rows(name, ctype, values):
    return f"static const {ctype} {name}[{len(values)}][{len(values[0])}] = {{\n" + "".join(
        "    {" + ", ".join(map(str, row)) + "},\n" for row in values) + "};\n"


def head_case(rng, index, folder):
    model = random_head(rng, index)
    path = folder / f"m{index}.onnx"
    path.write_bytes(model.SerializeToString())
    ir = importer.import_model(path)
    options = dict(storage=rng.choice(("sequential", "reuse")), eliminate_dead=rng.random() < .7, fold_zeros=rng.random() < .5)
    code, plan = lower_c.lower(ir, **options)
    width = ir["tensors"]["features"]["shape"][1]
    # Small inputs reach exact rounding ties; full-range ones reach saturation.
    vectors = [[0] * width, [-128] * width, [127] * width] + [
        rng.choices(range(-reach - (reach == 127), reach + 1), k=width) for reach in (1, 2, 4, 127, 127, 127)]
    results = [head_reference(model, vector) for vector in vectors]
    expected = [[v for output in outputs for v in output] for outputs, _ in results]
    check = ('#include "fault_nn.h"\nfv_nn_status fv_model_run(const int8_t *features, int64_t *output, size_t capacity);\n'
             + rows("inputs", "int8_t", vectors) + rows("expected", "int32_t", expected) + f"""int fv_case(void)
{{
    int64_t output[{len(expected[0])}];
    for (size_t row = 0; row < {len(vectors)}; ++row) {{
        if (fv_model_run(inputs[row], output, {len(expected[0])}) != FV_NN_OK)
            return 100 + (int)row;
        for (size_t i = 0; i < {len(expected[0])}; ++i)
            if (output[i] != expected[row][i])
                return 200 + (int)row;
    }}
    return 1;
}}
""")
    return code, check, dict(options, operators=[n["op"] for n in ir["nodes"]], workspace=plan["temporary_stack_bytes"],
                             saturated_inputs=sum(s for _, s in results), inputs=len(vectors))


def random_conv(rng, unit=1):
    """A network inside the native format's limits, scaled so that outputs saturate, vanish and spread.

    unit = 4 keeps it inside the 2.0 sequencer's limits: channels, hidden units and first-layer steps in whole words.
    """
    convs, cin, frames = [], 1, rng.randint(1, 9)
    if unit > 1 and rng.random() < .3:
        frames *= 4                                             # long windows, up to the size of the frozen networks
    signal = np.array([rng.choices(range(-128, 128), k=512)])

    def quantized(acc):
        target, multiplier = rng.choice((30, 127, 500)), rng.randint(1, 32767)
        ratio = max(int(np.abs(acc).max()), 1) * multiplier / target
        return dict(M=multiplier, shift=min(31, max(1, round(np.log2(max(ratio, 2))))))

    def matrix(*shape):
        limit = rng.choice((3, 40, 127))
        return np.array([rng.randint(-limit, limit) for _ in range(int(np.prod(shape)))]).reshape(shape)
    x = signal[:, None, :]
    for _ in range(3):
        step, stride = 1 if convs else unit, rng.randint(1, 4)
        taps, stride, cout = step * rng.randint(stride, stride + 6), step * stride, unit * rng.randint(1, 7)
        weight = matrix(cout, cin, taps)
        bias = [rng.randint(-2000, 2000) for _ in range(cout)]
        acc = ref._conv(x, weight, np.array(bias), stride)
        layer = dict(cin=cin, cout=cout, k=taps, s=stride, weight=weight.tolist(), bias=bias, **quantized(acc))
        x = ref.relu_rqnt8(acc, layer["M"], layer["shift"])
        convs.append(layer)
        cin = cout
    head, hidden, classes = rng.choice(("flat", "gap")), unit * rng.randint(1, 12), rng.randint(1, 6)
    window = frames * int(np.prod([c["s"] for c in convs]))
    features = cin if head == "gap" else frames * cin
    w1 = matrix(hidden, features)
    fc1 = dict(input="frame_sum" if head == "gap" else "frames", fan_in=features, weight=w1.tolist(),
               bias=[rng.randint(-3000, 3000) for _ in range(hidden)], **quantized(np.abs(w1).sum(axis=1) * 60))
    return dict(format=native.FORMAT, classes=[f"c{i}" for i in range(classes)], convs=convs, fc1=fc1,
                fc2=dict(weight=matrix(classes, hidden).tolist(), bias=[rng.randint(-500, 500) for _ in range(classes)]),
                arch=dict(window=window, hidden=hidden, classes=classes, head=head,
                          convs=[{k: c[k] for k in ("cin", "cout", "k", "s")} for c in convs]))


def engine_jobs(ir, count, skew=0):
    """Windows on a word, counted one by one, times their filters. A window starts at the ring's oldest frame, the
    rings start on a word of a workspace that itself starts `skew` bytes behind a word."""
    jobs, frames = 0, count
    for layer in ir["convs"]:
        frames //= layer["stride"]
        lanes = layer["taps"] * layer["input_channels"]
        starts = [skew + step * layer["stride"] * layer["input_channels"] % lanes for step in range(1, frames + 1)]
        jobs += layer["channels"] * sum(lanes % 4 == 0 and start % 4 == 0 for start in starts)
    whole = ir["head"] == "flat" and frames % ir["frames"] == 0 and skew == 0
    return jobs + len(ir["fc1"]["bias"]) * (whole and ir["frames"] * ir["convs"][-1]["channels"] % 4 == 0)


def engine_case(rng, index, folder):
    return conv_case(rng, index, folder, engine=True)


def conv_case(rng, index, folder, engine=False):
    model = random_conv(rng, rng.choice((1, 2, 4, 4)) if engine else 1)
    ir = native.parse(json.loads(json.dumps(model)), "0" * 64)
    stream_head = not engine and rng.random() < .5
    code, plan = native.lower(ir, stream_head=stream_head, engine=engine)
    window, stride, classes = ir["input_window"], ir["stride"], len(ir["classes"])
    counts = [window, window + stride, window + rng.randint(2, 5) * stride]
    longest = max(counts)
    inputs = [[rng.choice((-128, 127)) for _ in range(longest)]] + [rng.choices(range(-128, 128), k=longest) for _ in range(2)]
    expected = []
    for row in inputs:
        for count in counts:
            frames = ref.integer_layers(model, np.array([row[:count]]))
            logits, cls, _ = ref.integer_head(model, ref.windows_at(model, frames, [count - 1])[0])
            expected.append([int(v) for v in logits[0]] + [int(cls[0])])
    skew = rng.choice((0, 0, 0, 1, 2)) if engine else 0
    jobs = [engine_jobs(ir, count, skew) for count in counts]
    if engine and engine_jobs(ir, window) != sum(layer["engine_jobs"] for layer in plan["engine"].values()):
        raise ValueError(f"the lowering manifest counts other engine jobs: {plan['engine']}")
    check = ('#include "fault_nn.h"\nfv_nn_status fv_native_run(const int8_t *, size_t, int8_t *, size_t, int32_t *, size_t, size_t *);\n'
             + rows("inputs", "int8_t", inputs) + rows("expected", "int32_t", expected) + f"""
static const size_t counts[{len(counts)}] = {{{', '.join(map(str, counts))}}};
#ifdef HOST_V1
extern unsigned host_jobs, host_polls;
static const unsigned jobs[{len(counts)}] = {{{', '.join(map(str, jobs))}}};
#endif
int fv_case(void)
{{
    static _Alignas(4) int8_t scratch[{plan['workspace_bytes'] + skew}];
    int32_t logits[{classes}];
    size_t best;
    for (size_t run = 0; run < {len(expected)}; ++run) {{
#ifdef HOST_V1
        host_jobs = 0;
        host_polls = (unsigned)run % 3;
#endif
        if (fv_native_run(inputs[run / {len(counts)}], counts[run % {len(counts)}], scratch + {skew}, {plan['workspace_bytes']},
                          logits, {classes}, &best) != FV_NN_OK)
            return 100 + (int)run;
#ifdef HOST_V1
        if (host_jobs != jobs[run % {len(counts)}])
            return 400 + (int)run;
#endif
        for (size_t i = 0; i < {classes}; ++i)
            if (logits[i] != expected[run][i])
                return 200 + (int)run;
        if (best != (size_t)expected[run][{classes}])
            return 300 + (int)run;
    }}
    return 1;
}}
""")
    active = [float(np.mean(ref.integer_layers(model, np.array([inputs[1]])) > 0))]
    return code, check, dict(head=ir["head"], stream_head=stream_head, window=window, stride=stride, inputs=len(expected),
                             kernels=[[c["taps"], c["stride"], c["channels"]] for c in ir["convs"]],
                             workspace=plan["workspace_bytes"], active_last_layer=round(active[0], 3),
                             **({"engine_jobs": sum(jobs) * len(inputs)} if engine else {}))


def host_build(folder, name, code, check, warnings=STRICT):
    (folder / f"{name}.c").write_text(code)
    (folder / f"{name}_check.c").write_text(check)
    engine = ["-DHOST_V1", "-I", str(HOST_V1), "engine.o", "fault_nn_v1.o"] if "fault_nn_v1.h" in code else []
    done = subprocess.run(["gcc", "-O1", "-g0", *SANITIZE, *warnings, "-I", str(FAULT_NN), f"{name}.c",
                           f"{name}_check.c", "host_main.o", "fault_nn.o", *engine, "-o", name],
                          cwd=folder, capture_output=True, text=True)
    if done.returncode:
        raise ValueError(f"{name}: host compiler rejected generated C: {done.stderr[-600:]}")


def host_run(folder, name):
    done = subprocess.run([f"./{name}"], cwd=folder, capture_output=True, text=True, timeout=60)
    if done.returncode == 0:
        return None
    found = re.search(r"(runtime error|ERROR: AddressSanitizer)[^\n]*", done.stderr)
    return found[0] if found else done.stdout.strip() or f"exit {done.returncode}"


def target_run(folder, name, code, check):
    """SDK build and FaultSim. Returns (executed instructions, failure or None); the count is None if it does not fit."""
    work = folder / f"{name}_v1"
    work.mkdir()
    (work / "model.c").write_text(code)
    (work / "check.c").write_text(check)
    (work / "app.c").write_text("int fv_case(void);\nint main(void)\n{\n    return fv_case();\n}\n")
    build = work / "build"
    build.mkdir()
    profile, _ = load_profile("fv1-asic-core")
    engine = "fault_nn_v1.h" in code
    fast = (FAULT_NN / "fault_nn_v1.c", FAULT_NN / "fault_nn_v1.h", ROOT / "packages/fault-sdk/fault_v_isa.h") if engine else ()
    try:
        rom, symbols = build_soc.build(ROOT, build, execute, "riscv64-unknown-elf", profile, application=work / "app.c",
                                       extra_sources=(work / "model.c", work / "check.c", FAULT_NN / "fault_nn.c",
                                                      FAULT_NN / "fault_nn.h", *fast), compiler_runtime=True)
    except RuntimeError as error:
        text = "".join(p.read_text(errors="replace") for p in build.glob("link-*.stderr"))
        if "overflowed" in text or "exceeds static budget" in text or "will not fit" in text:
            return name, None, None
        return name, 0, f"{error}: {text[-400:]}"
    words = [int.from_bytes(rom[i:i + 4], "little") for i in range(0, len(rom), 4)]
    if engine:
        bus = timed.TimedBus(profile, trace_jobs=False)
        steps, halt = timed.run(words, bus, max_steps=STEPS)
    else:
        bus = soc.WordBus(profile)
        machine = core.Machine(words, bus)
        steps = 0
        while machine.halt is None and steps < STEPS:
            machine.step()
            steps += 1
        halt = machine.halt
    status = bus.output.get("program_status")
    good = halt == (9, symbols["halt"], 0) and status == 1
    return name, steps, None if good else f"halt {halt}, status {status} after {steps} instructions"


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--seed", type=int, default=20261222)
    parser.add_argument("--heads", type=int, default=160)
    parser.add_argument("--convs", type=int, default=120)
    parser.add_argument("--engines", type=int, default=120)
    parser.add_argument("--target", type=int, default=16, help="models per family that also run as v1 firmware in FaultSim")
    parser.add_argument("--fault-models", type=int, default=30, help="models per family used to catch each injected fault")
    parser.add_argument("--jobs", type=int, default=4)
    parser.add_argument("--trial", action="store_true", help="keep no receipt")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="fuzz-cc-trial-") as trial:
        parent = Path(trial) if args.trial else ROOT / "evidence"
        folder = parent / datetime.now(timezone.utc).strftime(f"fuzz-compiler-%Y%m%dT%H%M%SZ-{uuid4().hex[:8]}")
        folder.mkdir()
        return compare(args, folder)


def compare(args, folder):
    result = dict(run_id=folder.name, exit=1, seed=args.seed, evidence_level="SIM",
                  boundary="generated C on the host with sanitizers, and as v1 firmware in FaultSim; no RTL")
    failures, cases = [], []
    try:
        with tempfile.TemporaryDirectory(prefix="fuzz-cc-") as tmp, ThreadPoolExecutor(args.jobs) as pool:
            work = Path(tmp)
            (work / "host_main.c").write_text('#include <stdio.h>\nint fv_case(void);\nint main(void)\n{\n    int status = fv_case();\n'
                                              '    if (status != 1)\n        printf("status %d\\n", status);\n    return status != 1;\n}\n')
            subprocess.run(["gcc", "-O1", *SANITIZE, "-I", str(HOST_V1), "-I", str(FAULT_NN), "-c", "host_main.c",
                            str(HOST_V1 / "engine.c"), str(FAULT_NN / "fault_nn.c"), str(FAULT_NN / "fault_nn_v1.c")], cwd=work, check=True)
            for family, count, make in (("head", args.heads, head_case), ("conv", args.convs, conv_case),
                                        ("engine", args.engines, engine_case)):
                for index in range(count):
                    rng = random.Random(f"{args.seed}/{family}/{index}")
                    cases.append((family, f"{family}{index}", *make(rng, index, work)))
            print(f"{len(cases)} models generated", flush=True)

            def both(case):
                _, name, code, check, _ = case
                host_build(work, name, code, check)
                return name, host_run(work, name)
            failures += [f"{name} on the host: {why}" for name, why in pool.map(both, cases) if why]
            print(f"host runs done, {len(failures)} failures", flush=True)

            chosen = [c for f in ("head", "conv", "engine") for c in [c for c in cases if c[0] == f][:args.target]]
            with ProcessPoolExecutor(args.jobs) as processes:
                verdicts = list(processes.map(target_run, *zip(*((work, *c[1:4]) for c in chosen))))
            failures += [f"{name} in FaultSim: {why}" for name, _, why in verdicts if why]
            steps = [count for _, count, _ in verdicts if count]
            firmware = dict(executed=len(steps), does_not_fit=len(verdicts) - len(steps), instructions=sum(steps),
                            longest=max(steps, default=0))
            print(f"FaultSim runs done: {firmware}", flush=True)

            def caught(fault):
                family, label, pattern, replacement = fault
                changed = 0
                for case in [c for c in cases if c[0] == family][:args.fault_models]:
                    code = re.sub(pattern, replacement, case[2])
                    if code == case[2]:
                        continue
                    changed += 1
                    name = f"x{FAULTS.index(fault)}_{case[1]}"
                    host_build(work, name, code, case[3], warnings=["-w"])
                    why = host_run(work, name)
                    if why:
                        return dict(fault=label, family=family, caught_by=case[1], how=why, models_tried=changed)
                return dict(fault=label, family=family, caught_by=None, models_tried=changed)
            faults = list(pool.map(caught, FAULTS))
        operators = Counter(op for c in cases if c[0] == "head" for op in c[4]["operators"])
        result.update(models=dict(Counter(c[0] for c in cases)), comparisons=sum(c[4]["inputs"] for c in cases),
                      operators=dict(operators), storage=dict(Counter(c[4]["storage"] for c in cases if c[0] == "head")),
                      heads=dict(Counter(f"{c[4]['head']}{' stream' if c[4]['stream_head'] else ''}" for c in cases if c[0] == "conv")),
                      engine_jobs=sum(c[4]["engine_jobs"] for c in cases if c[0] == "engine"),
                      firmware=firmware, faults=faults, failures=failures)
        (folder / "models.json").write_text(json.dumps({c[1]: c[4] for c in cases}, indent=0) + "\n")
        missed = [f["fault"] for f in faults if not f["caught_by"]]
        if missed:
            failures.append(f"injected faults not caught: {missed}")
        result["exit"] = int(bool(failures))
    except Exception as error:
        result["error"] = f"{type(error).__name__}: {error}"
        raise
    finally:
        sources = [Path(__file__).resolve(), *(ROOT / "packages/fault-cc").glob("*.[pc]*"), *FAULT_NN.glob("*.[ch]"),
                   *HOST_V1.iterdir(), ROOT / "packages/fault-lab/int8_reference.py", ROOT / "packages/fault-sdk/build_soc.py",
                   *(ROOT / "packages/fault-sim" / name for name in ("core.py", "soc.py", "v1_timed.py"))]
        result["software_sha256"] = {p.relative_to(ROOT).as_posix(): sha(p.read_bytes()) for p in sorted(sources) if p.is_file()}
        result["files_sha256"] = {p.name: sha(p.read_bytes()) for p in folder.iterdir()}
        (folder / "receipt.json").write_text(json.dumps(result, indent=1) + "\n")
    print(json.dumps({k: v for k, v in result.items() if k not in ("software_sha256", "files_sha256")}, indent=1))
    return result["exit"]


if __name__ == "__main__":
    sys.exit(main())
