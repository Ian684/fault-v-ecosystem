"""fv cc import: small ONNX files made here, floating point and QDQ, against ONNX's reference implementation and the 2.0 reference."""
import contextlib
import io
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), *(str(ROOT / "packages" / name) for name in ("fault-cc", "fault-nn"))]

try:
    import numpy as np
    from onnx import TensorProto, helper, load_model_from_string, numpy_helper
except ImportError:
    raise unittest.SkipTest("needs onnx and numpy") from None

import fv  # noqa: E402
import native  # noqa: E402
import stream_v2  # noqa: E402
import trained_onnx  # noqa: E402

CHANNELS, HIDDEN, CLASSES = 6, 5, 3


def file(window=64, gap=False, causal=False, steps=None, swap=False, change=None, opset=17):
    """Two Conv1D layers and the head. `steps` = scales of the activations writes QuantizeLinear/DequantizeLinear pairs."""
    rng, nodes, weights = np.random.default_rng(1), [], {}

    def constant(name, value):
        weights[name] = np.asarray(value)
        return name

    def pair(value, scale, name):
        nodes.append(helper.make_node("QuantizeLinear", [value, constant(name + "s", np.float32(scale)), constant(name + "z", np.int8(0))], [name + "q"]))
        nodes.append(helper.make_node("DequantizeLinear", [name + "q", name + "s", name + "z"], [name]))
        return name

    def weight(name, shape):
        if steps is None:
            return constant(name, rng.normal(0, 0.5, shape).astype(np.float32))
        nodes.append(helper.make_node("DequantizeLinear", [constant(name + "i", rng.integers(-127, 128, shape, dtype=np.int8)), constant(name + "s", np.float32(0.01))], [name]))
        return name

    value, frames, inputs = "x", window, 1
    if steps:
        value = pair(value, steps[0], "a0")
    for i, (outputs, taps, stride) in enumerate(((CHANNELS, 6, 4), (CHANNELS, 4, 2))):
        pad = taps - stride if causal else 0
        nodes.append(helper.make_node("Conv", [value, weight(f"w{i}", (outputs, inputs, taps)), constant(f"b{i}", rng.normal(0, 0.1, outputs).astype(np.float32))],
                                      [f"c{i}"], name=f"conv{i}", strides=[stride], pads=[pad, 0]))
        nodes.append(helper.make_node("Relu", [f"c{i}"], [f"r{i}"], name=f"relu{i}"))
        value = pair(f"r{i}", steps[i + 1], f"a{i + 1}") if steps else f"r{i}"
        frames, inputs = (frames + pad - taps) // stride + 1, outputs
    if gap:
        nodes.append(helper.make_node("GlobalAveragePool", [value], ["g"], name="mean"))
        value = "g"
    elif swap:
        nodes.append(helper.make_node("Transpose", [value], ["t"], perm=[0, 2, 1], name="swap"))
        value = "t"
    nodes.append(helper.make_node("Flatten", [value], ["f"], name="flat"))
    features = CHANNELS * (1 if gap else frames)
    nodes.append(helper.make_node("Gemm", ["f", weight("w2", (HIDDEN, features)), constant("b2", np.zeros(HIDDEN, np.float32))], ["h"], name="fc1", transB=1))
    nodes.append(helper.make_node("Relu", ["h"], ["hr"], name="relu2"))
    value = pair("hr", steps[3], "a3") if steps else "hr"
    nodes.append(helper.make_node("Gemm", [value, weight("w3", (CLASSES, HIDDEN)), constant("b3", np.zeros(CLASSES, np.float32))], ["y"], name="fc2", transB=1))
    if change:
        change(nodes, weights)
    graph = helper.make_graph(nodes, "net", [helper.make_tensor_value_info("x", TensorProto.FLOAT, [1, 1, window])],
                              [helper.make_tensor_value_info(nodes[-1].output[0], TensorProto.FLOAT, [1, CLASSES])],
                              [numpy_helper.from_array(value, name) for name, value in weights.items()])
    return helper.make_model(graph, opset_imports=[helper.make_opsetid("", opset)], ir_version=8).SerializeToString()


def data(window=64, count=40):
    return np.random.default_rng(2).normal(0, 1, (count, window)), None


class TrainedOnnxTest(unittest.TestCase):
    def test_same_answers_as_the_file(self):
        for options in ({}, {"gap": True}, {"causal": True}, {"swap": True}, {"causal": True, "gap": True}):
            with self.subTest(**options):
                model, report = trained_onnx.convert(file(**options), data())
                result = report["comparison"]
                self.assertEqual(result["windows"], 20)
                self.assertGreaterEqual(result["same_class"], 18)
                self.assertLess(result["logit_difference"]["mean"], 0.05 * result["logit_difference"]["largest_logit"])
                self.assertEqual([layer["cout"] for layer in model["convs"]], [8, 8])     # 6 channels and two of zeros
                self.assertTrue(any("no answer changes" in text for text in report["exact_changes"]))

    def test_measured_network_is_the_one_that_is_compiled(self):
        for options in ({}, {"gap": True}, {"causal": True}):
            with self.subTest(**options):
                raw = file(**options)
                model, report = trained_onnx.convert(raw, data())
                net = trained_onnx.fitted(trained_onnx.Reader(load_model_from_string(raw)).network())
                samples = trained_onnx.steps_of(data()[0][:4, :net.used], report["input"]["scale"])
                ir, length = native.parse(model, "0" * 64), -(-net.used // net.stride) * net.stride
                for window, logits in zip(samples, trained_onnx.integer_logits(model, samples)):
                    stream = [0] * (length - net.used) + window.tolist()
                    self.assertEqual(stream_v2.stream(ir, stream, length)[0][0], logits.tolist())

    def test_integers_of_a_quantized_file_are_kept(self):
        raw = file(steps=(0.03, 0.05, 0.1, 0.2), causal=True)
        newer = file(steps=(0.03, 0.05, 0.1, 0.2), causal=True, opset=21)
        self.assertEqual(trained_onnx.convert(raw, data())[1]["comparison"], trained_onnx.convert(newer, data())[1]["comparison"])
        for examples in (None, data()):
            model, report = trained_onnx.convert(raw, examples)
            self.assertEqual({layer["weights_from"] for layer in report["layers"]}, {"the integers in the file"})
            self.assertEqual(report["activation_ranges"], "from the quantizers in the file")
            self.assertAlmostEqual(report["input"]["scale"], 0.03, places=6)
        self.assertEqual(report["comparison"]["same_class"], 40)
        kept = next(numpy_helper.to_array(item) for item in load_model_from_string(raw).graph.initializer if item.name == "w0i")
        self.assertEqual(np.array(model["convs"][0]["weight"])[:6, :, :6][:, :, ::-1].tolist(), kept.tolist())

    def test_labels_are_counted(self):
        values, _ = data()
        labels = np.zeros(len(values), dtype=int)
        result = trained_onnx.convert(file(), (values, labels))[1]["comparison"]
        self.assertEqual(set(result["correct"]), {"file", "int8"})

    def test_batch_normalization_is_part_of_the_layer(self):
        def change(nodes, weights):
            at = next(i for i, node in enumerate(nodes) if node.name == "relu0")
            for name, value in zip("smtv", (np.linspace(.5, 2, 6), np.linspace(-.2, .2, 6), np.full(6, .1), np.linspace(.3, 3, 6))):
                weights["n" + name] = value.astype(np.float32)
            nodes.insert(at, helper.make_node("BatchNormalization", ["c0", "ns", "nm", "nt", "nv"], ["n0"], name="norm"))
            nodes[at + 1].input[0] = "n0"
        raw = file(change=change)
        net, values = trained_onnx.fitted(trained_onnx.Reader(load_model_from_string(raw)).network()), data()[0]
        wanted = trained_onnx.answers(load_model_from_string(raw), net, values)
        got = trained_onnx.activations(net, values)[-1] @ net.dense[1].weight.T + net.dense[1].bias
        np.testing.assert_allclose(got, wanted, atol=1e-4)

    def test_what_the_hardware_cannot_run_is_refused(self):
        def attribute(name, key, value):
            def change(nodes, weights):
                node = next(node for node in nodes if node.name == name)
                kept = [item for item in node.attribute if item.name != key]
                del node.attribute[:]
                node.attribute.extend([*kept, helper.make_attribute(key, value)])
            return change

        def drop(name):
            def change(nodes, weights):
                at = next(i for i, node in enumerate(nodes) if node.name == name)
                nodes[at + 1].input[0] = nodes[at].input[0]
                del nodes[at]
            return change

        def operator(name, kind):
            def change(nodes, weights):
                next(node for node in nodes if node.name == name).op_type = kind
            return change

        for reason, change in (
                ("after the window", attribute("conv1", "pads", [0, 2])), ("multiple of 4", attribute("conv0", "strides", [2])),
                ("no ReLU after conv0", drop("relu0")), ("operator Sigmoid", operator("relu1", "Sigmoid")),
                ("operator MaxPool|operator GlobalMaxPool", operator("mean", "GlobalMaxPool")),
                ("alpha", attribute("fc1", "alpha", 2.0))):
            with self.subTest(reason=reason), self.assertRaisesRegex(ValueError, f"UNSUPPORTED: .*({reason})"):
                trained_onnx.convert(file(gap=True, change=change), data())
        with self.assertRaisesRegex(ValueError, "no activation ranges"):
            trained_onnx.convert(file())
        with self.assertRaisesRegex(ValueError, "windows of 64 samples"):
            trained_onnx.convert(file(), data(window=60))
        for raw in (b"", b"not a model"):
            with self.assertRaises(ValueError):
                trained_onnx.convert(raw)

    def test_command_writes_a_network_that_the_compiler_reads(self):
        with TemporaryDirectory(prefix="trained-") as temp:
            temp = Path(temp)
            (temp / "net.onnx").write_bytes(file())
            np.savez(temp / "data.npz", x=data()[0], y=np.zeros(40, dtype=int))
            shown = io.StringIO()
            command = ["fv", "cc", "import", str(temp / "net.onnx"), "--data", str(temp / "data.npz"),
                       "--classes", "good,worn,broken", "--output", str(temp / "net.json")]
            with contextlib.redirect_stdout(shown), mock.patch.object(sys, "argv", command):
                fv.main()
            self.assertIn("correct", json.loads(shown.getvalue())["comparison"])
            ir = fv.native_model(temp / "net.json")
            self.assertEqual(ir["classes"], ["good", "worn", "broken"])


if __name__ == "__main__":
    unittest.main()
