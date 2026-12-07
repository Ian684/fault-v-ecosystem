"""Compare the production FaultNN C kernels with an independent Python integer oracle."""
from collections import Counter
import ctypes as c
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import random
import subprocess
from tempfile import TemporaryDirectory
from uuid import uuid4


ROOT = Path(__file__).resolve().parents[1]
NN = ROOT / "packages/fault-nn"
SEED = 0xFA017
I8, I16, I32, SIZE = c.c_int8, c.c_int16, c.c_int32, c.c_size_t
P8, P32, PSIZE = c.POINTER(I8), c.POINTER(I32), c.POINTER(SIZE)


class View(c.Structure):
    _fields_ = [("data", P8), ("length", SIZE)]

class View32(c.Structure):
    _fields_ = [("data", P32), ("length", SIZE)]


class Quant(c.Structure):
    _fields_ = [("multiplier", I16), ("shift", c.c_uint8), ("zero_point", I8)]

class Stream(c.Structure):
    _fields_ = [("history", View), ("channels", SIZE), ("cursor", SIZE)]


class Tensor(c.Structure):
    _fields_ = [("data", P8), ("bytes", SIZE), ("rows", SIZE), ("columns", SIZE),
                ("row_stride", SIZE), ("column_stride", SIZE), ("zero_point", I8), ("region", c.c_int)]


class Workspace(c.Structure):
    _fields_ = [("data", P32), ("bytes", SIZE), ("region", c.c_int), ("owner", c.c_uint32)]


def views(values):
    data = (I8 * len(values))(*values)
    return View(data, len(values))


def limit(value, bits):
    return sorted((-(2 ** (bits - 1)), value, 2 ** (bits - 1) - 1))[1]


def round_ratio(value, denominator):
    integer, remainder = divmod(abs(value), denominator)
    rounded = integer + (2 * remainder >= denominator)
    return rounded if value >= 0 else -rounded


def quantize(value, q):
    return limit(round_ratio(value * q.multiplier, 2 ** q.shift) + q.zero_point, 8)


def bind(library):
    signatures = {
        "dot": [View, View, I32, P32],
        "dense": [View, View, P32, SIZE, Quant, P8],
        "requantize": [I32, Quant, P8],
        "argmax": [View, PSIZE],
        "binary": [View, View, c.c_int, View],
        "clamp": [View, I8, I8, View],
        "conv1d": [View, SIZE, View, SIZE, P32, SIZE, SIZE, c.c_int, Quant, View],
        "pool": [View, SIZE, SIZE, c.c_int, View],
        "stream_init": [c.POINTER(Stream), View, SIZE],
        "stream_push": [c.POINTER(Stream), View, View, P32, Quant, View],
        "matmul": [View, SIZE, View, P32, Quant, View],
        "binary_i32": [View32, View32, c.c_int, View32],
        "clamp_i32": [View32, I32, I32, View32],
        "argmax_i32": [View32, PSIZE],
        "tensor_dot_rows": [c.POINTER(Tensor), c.POINTER(Tensor), I32, c.POINTER(Workspace), c.c_uint32],
    }
    functions = {}
    for name, signature in signatures.items():
        function = getattr(library, f"fv_nn_{name}")
        function.argtypes = signature
        function.restype = c.c_int
        functions[name] = function
    return functions


def verify_tensor(fn):
    randomizer = random.Random(SEED ^ 0x674)
    comparison_count = 0
    for _ in range(250):
        rows, cols = randomizer.randint(1, 8), randomizer.randint(1, 56)
        a = views([randomizer.randint(-128, 127) for _ in range(rows * cols * 3)])
        b = views([randomizer.randint(-128, 127) for _ in range(rows * cols * 2)])
        az, bz = (randomizer.randint(-128, 127) for _ in range(2))
        left = Tensor(a.data, a.length, rows, cols, cols * 3, 3, az, 3)
        right = Tensor(b.data, b.length, rows, cols, 2, rows * 2, bz, 0)
        out = (I32 * rows)()
        workspace = Workspace(out, c.sizeof(out), 0, 42)
        bias = randomizer.choice([2**31 - 1, -2**31, randomizer.randint(-300, 300)])
        expected = [limit(bias + sum((a.data[i * cols * 3 + 3 * j] - az)
                                     * (b.data[2 * i + j * rows * 2] - bz) for j in range(cols)), 32)
                    for i in range(rows)]
        if fn(left, right, bias, workspace, 42) != 0 or list(out) != expected:
            raise ValueError("strided dot differs from independent integer oracle")
        comparison_count += rows

    original = list(out)
    tests = (
        (left, workspace, 1, 1),
        (left, Workspace(out, c.sizeof(out) - 1, 0, 42), 42, 1),
        (left, Workspace(out, c.sizeof(out), 3, 42), 42, 1),
        (Tensor(a.data, 1, 2, 2, 2, SIZE(-1).value, az, 0), workspace, 42, 1),
        (Tensor(c.cast(c.c_void_p(SIZE(-1).value), P8), 4, 2, 2, 2, 1, az, 0), workspace, 42, 1),
        (Tensor(a.data, a.length, rows + 1, cols, left.row_stride, 3, az, 0), workspace, 42, 1),
        (left, Workspace(c.cast(a.data, P32), c.sizeof(out), 0, 42), 42, 2),
    )
    input_before = a.data[:a.length]
    for view, buffer, owner, code in tests:
        if fn(view, right, bias, buffer, owner) != code:
            raise ValueError("invalid tensor capacity, owner, region or alias was accepted")
    if list(out) != original or a.data[:a.length] != input_before:
        raise ValueError("invalid tensor call changed inputs or output")
    return 250, comparison_count, len(tests)


def verify(fn):
    rng = random.Random(SEED)
    cases, comparisons = Counter(), Counter()

    def vector(length, low=-128, high=127):
        return [rng.randint(low, high) for _ in range(length)]

    def check(name, code, observed, expected):
        if code or observed != expected:
            raise ValueError(f"{name} case {cases[name]}: {code}, {observed} != {expected}")
        cases[name] += 1
        comparisons[name] += len(expected) if isinstance(expected, list) else 1

    for iteration in range(1500):
        n = rng.randint(1, 81)
        a, b = vector(n), vector(n)
        x, y, out = views(a), views(b), views([0] * n)
        acc, index, out8 = I32(), SIZE(), I8()
        bias = rng.choice((2 ** 31 - 1, -(2 ** 31), rng.randint(-1024, 1024)))
        q = Quant(rng.randint(-32768, 32767), rng.randint(0, 31), rng.randint(-128, 127))
        product = sum(i * j for i, j in zip(a, b))
        code = fn["dot"](x, y, bias, c.byref(acc))
        check("dot", code, acc.value, limit(product + bias, 32))
        value = rng.randint(-(2 ** 31), 2 ** 31 - 1)
        code = fn["requantize"](value, q, c.byref(out8))
        check("requantize", code, out8.value, quantize(value, q))
        code = fn["argmax"](x, c.byref(index))
        check("argmax", code, index.value, a.index(max(a)))
        for op, name, sign in ((0, "add", 1), (1, "subtract", -1)):
            code = fn["binary"](x, y, op, out)
            check(name, code, out.data[:n], [limit(i + sign * j, 8) for i, j in zip(a, b)])
        lower, upper = sorted(vector(2)) if iteration % 2 else (0, 127)
        code = fn["clamp"](x, lower, upper, out)
        check("clamp" if iteration % 2 else "relu", code, out.data[:n],
              [max(lower, min(upper, item)) for item in a])
        window, stride = rng.randint(1, n), rng.randint(1, 7)
        windows = [a[i:i + window] for i in range(0, n - window + 1, stride)]
        pooled = views([0] * len(windows))
        for kind, name, expected in (
            (0, "max_pool", [max(row) for row in windows]),
            (1, "avg_pool", [round_ratio(sum(row), window) for row in windows]),
        ):
            code = fn["pool"](x, window, stride, kind, pooled)
            check(name, code, pooled.data[:pooled.length], expected)
        rows = rng.randint(1, 12)
        weights, biases = vector(n * rows), vector(rows, -1024, 1024)
        dense = (I8 * rows)()
        code = fn["dense"](x, views(weights), (I32 * rows)(*biases), rows, q, dense)
        expected = [quantize(limit(sum(u * v for u, v in zip(a, weights[j*n:(j+1)*n]))
                                   + biases[j], 32), q) for j in range(rows)]
        check("dense", code, list(dense), expected)

        frames, channels, filters = rng.randint(1, 20), rng.randint(1, 4), rng.randint(1, 6)
        padding = iteration % 2
        taps = rng.randint(1, 7 if padding else min(7, frames))
        stride = rng.randint(1, 5)
        sample = vector(frames * channels)
        kernel = vector(filters * taps * channels)
        biases = vector(filters, -1024, 1024)
        padded = ([0] * ((taps - 1) * channels) if padding else []) + sample
        width = taps * channels
        expected = []
        for i in range(0, len(padded) - width + 1, stride * channels):
            patch = padded[i:i + width]
            for f in range(filters):
                weighted = sum(u * v for u, v in zip(patch, kernel[f*width:(f+1)*width]))
                expected.append(quantize(limit(biases[f] + weighted, 32), q))
        conv = views([0] * len(expected))
        code = fn["conv1d"](views(sample), channels, views(kernel), taps, (I32 * filters)(*biases),
                            filters, stride, padding, q, conv)
        check("conv1d", code, conv.data[:conv.length], expected)

        frames = rng.randint(1, 15)
        stream = Stream()
        history = views([127] * width)
        out_frame = views([0] * filters)
        stream_weights = vector(filters * width)
        typed_weights = views(stream_weights)
        stream_bias = vector(filters, -1024, 1024)
        typed_bias = (I32 * filters)(*stream_bias)
        stream_signal = vector(frames * channels)
        stream_padded = [0] * ((taps - 1) * channels) + stream_signal
        expected = []
        observed = []
        code = fn["stream_init"](c.byref(stream), history, channels)
        check("stream_init", code, history.data[:width], [0] * width)
        for t in range(frames):
            start = t * channels
            frame = stream_signal[start:start + channels]
            patch = stream_padded[start:start + width]
            code = fn["stream_push"](c.byref(stream), views(frame), typed_weights,
                                     typed_bias, q, out_frame)
            if code:
                raise ValueError(f"stream rejected frame {t} of case {iteration}: {code}")
            observed.extend(out_frame.data[:filters])
            for f in range(filters):
                weighted = sum(u * v for u, v in zip(patch, stream_weights[f*width:(f+1)*width]))
                expected.append(quantize(limit(stream_bias[f] + weighted, 32), q))
        check("stream", 0, observed, expected)

        lhs = vector(n, -(2**31), 2**31 - 1)
        rhs = vector(n, -(2**31), 2**31 - 1)
        lhs32 = View32((I32 * n)(*lhs), n)
        rhs32 = View32((I32 * n)(*rhs), n)
        out32 = View32((I32 * n)(), n)
        for op, name, sign in ((0, "add_i32", 1), (1, "subtract_i32", -1)):
            code = fn["binary_i32"](lhs32, rhs32, op, out32)
            check(name, code, out32.data[:n], [limit(a + sign * b, 32) for a, b in zip(lhs, rhs)])
        lo, hi = sorted(vector(2, -(2**31), 2**31 - 1))
        code = fn["clamp_i32"](lhs32, lo, hi, out32)
        check("clamp_i32", code, out32.data[:n], [max(lo, min(hi, v)) for v in lhs])
        code = fn["argmax_i32"](lhs32, c.byref(index))
        check("argmax_i32", code, index.value, lhs.index(max(lhs)))
        batch = rng.randint(2, 5)
        features = rng.randint(1, 27)
        lhs = [vector(features) for _ in range(batch)]
        weights = [vector(features) for _ in range(filters)]
        biases = vector(filters, -(2**31), 2**31 - 1)
        y = views([0] * (filters * batch))
        code = fn["matmul"](views(sum(lhs, [])), features, views(sum(weights, [])),
                            (I32 * filters)(*biases), q, y)
        expected = [quantize(limit(sum(a * b for a, b in zip(row, w)) + b0, 32), q)
                    for row in lhs for w, b0 in zip(weights, biases)]
        check("matmul", code, y.data[:y.length], expected)

    for val in (-3, -1, 1, 3, -(2 ** 31), 2 ** 31 - 1):
        q = Quant(1, 1, 0)
        code = fn["requantize"](val, q, c.byref(out8))
        check("requantize_directed", code, out8.value, quantize(val, q))
    tied = views([127, 127, -128, 127])
    code = fn["argmax"](tied, c.byref(index))
    check("argmax_directed", code, index.value, 0)
    same = views([1, -2, 3])
    invalid = [
        ("wrong dot length", fn["dot"](same, views([1]), 0, c.byref(acc)), 1),
        ("invalid shift", fn["requantize"](1, Quant(1, 32, 0), c.byref(out8)), 1),
        ("zero window", fn["pool"](same, 0, 1, 0, out), 1),
        ("oversized dense", fn["dense"](same, same, c.pointer(I32(0)), 2, q, out.data), 1),
        ("unknown padding", fn["conv1d"](same, 1, same, 3, c.pointer(I32(0)), 1, 1, 2, q, out), 1),
        ("alias add", fn["binary"](same, same, 0, same), 2),
        ("alias clamp", fn["clamp"](same, 0, 127, same), 2),
        ("alias pool", fn["pool"](same, 1, 1, 0, same), 2),
        ("wrong stream workspace", fn["stream_init"](c.byref(stream), views([0]), 2), 1),
        ("invalid matmul channels", fn["matmul"](same, 2, same, c.pointer(I32(0)), q, same), 1),
        ("alias matmul output", fn["matmul"](same, 3, same, c.pointer(I32(0)), q,
                                            View(same.data, 1)), 2),
        ("alias i32 binary", fn["binary_i32"](lhs32, rhs32, 0, lhs32), 2),
        ("inverted i32 clamp", fn["clamp_i32"](lhs32, 1, -1, out32), 1),
    ]
    for name, got, expected in invalid:
        if got != expected:
            raise ValueError(f"{name}: {got} != {expected}")
    if same.data[:same.length] != [1, -2, 3]:
        raise ValueError("failed operation modified aliased input")
    return cases, comparisons, len(invalid)


def main():
    flags = ["-std=c11", "-O2", "-Wall", "-Wextra", "-Wconversion", "-Werror",
             "-fsanitize=undefined", "-fno-sanitize-recover=all", "-fPIC", "-shared"]
    with TemporaryDirectory() as folder:
        library = Path(folder) / "fault_nn.so"
        subprocess.run(["gcc", *flags, str(NN / "fault_nn.c"), "-o", str(library)], check=True)
        functions = bind(c.CDLL(str(library)))
        cases, comparisons, rejected = verify(functions)
        cases["tensor_dot_rows"], comparisons["tensor_dot_rows"], negative = verify_tensor(functions["tensor_dot_rows"])
        rejected += negative
    run_id = datetime.now(timezone.utc).strftime("k2-nn-scalar-%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    folder = ROOT / "evidence" / run_id
    folder.mkdir()
    result = {"run_id": run_id, "exit": 0, "seed": SEED,
              "cases_by_kernel": cases, "scalar_comparisons_by_kernel": comparisons,
              "case_count": sum(cases.values()), "scalar_comparisons": sum(comparisons.values()),
              "negative_cases": rejected, "compiler": subprocess.check_output(["gcc", "-dumpfullversion"],
              text=True).strip(), "flags": flags, "scope": "Independent host scalar cross-check under UBSan.",
              "source_sha256": {p.name: sha256(p.read_bytes()).hexdigest()
                                for p in (NN / "fault_nn.c", NN / "fault_nn.h", Path(__file__))}}
    randomized = {name: count for name, count in cases.items() if not name.endswith("_directed")}
    if min(randomized.values()) < 50 or sum(randomized.values()) < 10_000 or sum(comparisons.values()) < 100_000:
        raise ValueError("randomized kernel coverage fell below NN03 thresholds")
    result["randomized_cases_by_kernel"] = randomized
    raw = folder / "kernel-counts.json"
    raw.write_text(json.dumps({"cases": cases, "comparisons": comparisons, "negative": rejected}, indent=2) + "\n",
                   encoding="utf-8", newline="\n")
    result["files_sha256"] = {raw.name: sha256(raw.read_bytes()).hexdigest()}
    (folder / "receipt.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
