"""Depthwise v1 fixtures. All expected values come from compact NCL filters."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from run_rtl import ROOT, load_profile, sha
from run_scenario_b_gpio import FREEZES, simulate, tune_window

try:
    import numpy as np
    import onnx
except ImportError:
    onnx = None

sys.path.insert(0, str(ROOT / "packages/fault-cc"))
import native
import native_onnx

ARCHIVE = ROOT / "evidence/k3-cc-applied-kernels-20261210T040055Z-01714da7"
GRAPHS = ROOT / "evidence/k8-scenario-b-onnx-20261207T123622Z-da4c8ddb"
RISCV_GCC = shutil.which("riscv64-unknown-elf-gcc")


def fixture(seed):
    rng = np.random.default_rng(seed)
    c = 2 + seed % 2
    sample = rng.integers(-128, 128, 8, dtype=np.int8)
    x = sample[None].astype(np.int64)
    layers = []
    for i, (k, stride) in enumerate([(1, 1), (3, 2), (2, 1)]):
        w = rng.integers(-4, 5, (c, k))
        b = rng.integers(-10, 11, c)
        if i == 2:
            # Always include a positive half tie, saturation and negative clipping across seeds.
            w[0] = 0
            b[0] = [1, 301, -3][seed % 3]
        padded = np.pad(x, ((0, 0), (k - stride, 0)))
        windows = np.lib.stride_tricks.sliding_window_view(padded, k, axis=1)[:, ::stride]
        sums = (windows * w[:, None, :]).sum(axis=2) + b[:, None]
        x = np.clip((sums + 1) // 2, 0, 127)
        # Build the canonical graph, independently of the importer and C lowering.
        weights = w[:, ::-1, None]
        if i:
            weights = weights * np.eye(c, dtype=int)[:, None, :]
        layers.append(dict(weights=weights.reshape(c, -1).tolist(), bias=b.tolist(), multiplier=1, shift=1,
                           input_channels=c if i else 1, channels=c, taps=k, stride=stride))
        if i:
            layers[-1]["depthwise_op"] = "Conv" if (seed + i) % 2 else "ConvInteger"
    features = x.T.flatten()
    n = len(features)
    offsets = np.arange(n) * 100003 - 500000
    identity = np.eye(n, dtype=int).tolist()
    ir = dict(convs=layers, input_window=len(sample), head="flat", classes=list(map(str, range(n))),
              fc1=dict(weights=identity, bias=[0]*n, multiplier=2, shift=1),
              fc2=dict(weights=identity, bias=offsets.tolist()))
    return native_onnx.export_model(ir), sample, features.astype(np.int8), offsets


def compile_v1(model, sample, out, backend):
    cmd = [sys.executable, "-B", str(ROOT / "fv.py"), "cc", "compile", str(model),
           "--target", "fv1-asic-core", "--mode", "full", "--input", str(sample),
           "--out", str(out), "--backend", backend]
    return json.loads(subprocess.check_output(cmd, cwd=ROOT))


def check_frozen(work):
    raw = (ARCHIVE / "receipt.json").read_bytes()
    if sha(raw) != "60cf533cb3e922dacced8b4eab8381fa2f92dd130f07717815b1e51192e7ace1":
        raise ValueError("changed baseline receipt")
    baseline = json.loads(raw)["models"]
    results = {}
    for name in FREEZES:
        old = json.loads((ARCHIVE / f"{name}-deployment.json").read_bytes())
        out, window = work / name, work / f"{name}.int8"
        window.write_bytes(tune_window(name))
        built = compile_v1(GRAPHS / name / "model.onnx", window, out, baseline[name]["backend"])
        digest = sha((out / "firmware.fvp").read_bytes())
        if digest != baseline[name]["package_sha256"] or built["memory"] != old["memory"]:
            raise ValueError(f"{name}: package or memory changed")
        for artifact in ("gpio-input.bin", "model.c"):
            if sha((out / artifact).read_bytes()) != old["files_sha256"][artifact]:
                raise ValueError(f"{name}: changed {artifact}")
        results[name] = dict(before=baseline[name]["package_sha256"], after=digest,
                             memory=built["memory"], backend=baseline[name]["backend"])
    return results


def run_case(seed, work):
    graph, sample, expected, offsets = fixture(seed)
    model = work / "model.onnx"
    model.write_bytes(graph.SerializeToString())
    data = work / "sample.int8"
    data.write_bytes(sample.tobytes())
    app = work / "app"
    deployment = compile_v1(model, data, app, "packed" if seed % 2 else "scalar")
    profile, _ = load_profile("fv1-asic-core")
    stream = (app / "gpio-input.bin").read_bytes()
    sim = simulate(stream, (app / "firmware.bin").read_bytes(), profile)
    logits = (expected + offsets).astype("<i4")
    uart = logits.tobytes() + bytes([logits.argmax(), ord("N")])
    actual = np.frombuffer(bytes(sim["uart"][:-2]), dtype="<i4")
    np.testing.assert_array_equal(actual - offsets, expected)
    if bytes(sim["uart"]) != uart or sim["gpio_bits"] != 8 * len(stream):
        raise ValueError("FaultSim UART or GPIO mismatch")
    return dict(seed=seed, int8=expected.tolist(), logits=logits.tolist(), uart=list(uart), sim=sim,
                memory=deployment["memory"], package_sha256=sha((app / "firmware.fvp").read_bytes()))


@unittest.skipUnless(onnx, "FaultCC ONNX environment required")
class DepthwiseTests(unittest.TestCase):
    def test_random_onnx(self):
        from onnx.reference import ReferenceEvaluator
        for seed in range(12):
            graph, sample, expected, offsets = fixture(seed)
            onnx.checker.check_model(graph)
            logits, _ = ReferenceEvaluator(graph).run(None, {"samples": sample[None, None]})
            np.testing.assert_array_equal(logits[0] - offsets, expected)
            with tempfile.TemporaryDirectory() as d:
                path = Path(d) / "m.onnx"
                path.write_bytes(graph.SerializeToString())
                ir = native_onnx.import_model(path)
                self.assertEqual(native_onnx.export_model(ir), graph)
                with self.assertRaisesRegex(ValueError, "scratch"):
                    native.lower_external(ir, 1)

    def test_reject_float_rewrite_and_bad_group_shape(self):
        for change in ("cast", "shape"):
            with self.subTest(change=change), tempfile.TemporaryDirectory() as d:
                graph = fixture(0)[0]
                if change == "cast":
                    cast = next(n for n in graph.graph.node if n.name == "conv1_i32")
                    cast.attribute[0].i = onnx.TensorProto.INT8
                    error = "canonical"
                else:
                    w = next(t for t in graph.graph.initializer if t.name == "conv1_weights")
                    w.dims[:] = [1, 2, 3]
                    error = "depthwise"
                path = Path(d) / "bad.onnx"
                path.write_bytes(graph.SerializeToString())
                with self.assertRaisesRegex(ValueError, error):
                    native_onnx.import_model(path)

    def test_rejections(self):
        from onnx import helper
        for attr, value in (("group", 3), ("pads", [0, 1]), ("strides", [0]),
                            ("dilations", [2]), ("auto_pad", "SAME_UPPER"), ("kernel_shape", [3])):
            with self.subTest(attr=attr), tempfile.TemporaryDirectory() as d:
                graph = fixture(0)[0]
                node = next(n for n in graph.graph.node if n.name == "conv1")
                replacement = helper.make_attribute(attr, value)
                for a in node.attribute:
                    if a.name == attr:
                        a.CopyFrom(replacement)
                        break
                else:
                    node.attribute.append(replacement)
                path = Path(d) / "bad.onnx"
                path.write_bytes(graph.SerializeToString())
                with self.assertRaisesRegex(ValueError, "conv1"):
                    native_onnx.import_model(path)

    @unittest.skipUnless(RISCV_GCC, "needs the RISC-V GCC; the Linux host suite runs it")
    def test_four_packages(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(set(check_frozen(Path(d))), set(FREEZES))

    @unittest.skipUnless(RISCV_GCC, "needs the RISC-V GCC; the Linux host suite runs it")
    def test_faultsim(self):
        for seed in range(3):
            with self.subTest(seed=seed), tempfile.TemporaryDirectory() as d:
                run_case(seed, Path(d))
