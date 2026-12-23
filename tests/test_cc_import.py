"""FaultCC reads files that a user gives it: every graph outside the supported subset is refused with its reason.

Answers of accepted graphs come from the ONNX reference evaluator. tests/run_cc_import.py and tests/fuzz_compiler.py
compare many more graphs."""
from copy import deepcopy
from fractions import Fraction
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

from fv import ROOT

sys.path.insert(0, str(ROOT / "packages/fault-cc"))
import importer  # noqa: E402
import lower_c  # noqa: E402
import native  # noqa: E402

try:
    import numpy as np
    import onnx
    from onnx import TensorProto as T, helper, numpy_helper
    from onnx.reference import ReferenceEvaluator
    import native_onnx
    from run_cc_import import classifier
    from test_cc_depthwise import fixture
except ImportError:
    onnx = None


def refusals(test, load, base, table):
    """Each (reason, change) of the table must make load() refuse the changed copy with that reason."""
    for number, (reason, change) in enumerate(table):
        with test.subTest(number=number, reason=reason):
            changed = deepcopy(base())
            change(changed)
            with test.assertRaisesRegex(ValueError, reason):
                load(changed)


class Files(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "model"

    def read(self, module, raw):
        self.path.write_bytes(raw)
        return module.import_model(self.path)


@unittest.skipUnless(onnx, "FaultCC ONNX environment required")
class IntegerGraphTests(Files):
    WEIGHTS, BIAS = [[3, -128, 0], [-7, 5, 127]], [10, -20, 30]

    def graph(self):
        """[1, 2] INT8 -> MatMulInteger -> Add -> ArgMax, three classes."""
        return classifier(np.array(self.WEIGHTS, dtype=np.int8), np.array(self.BIAS, dtype=np.int32))

    def quantized(self, shift=3, scale=1.0):
        """[1, 2] INT8 -> QLinearMatMul -> ArgMax, three classes."""
        scales = {"xs": scale, "ws": .5, "ys": scale * .5 * 2**shift}
        nodes = [helper.make_node("QLinearMatMul", ["features", "xs", "xz", "weights", "ws", "wz", "ys", "yz"], ["scores"]),
                 helper.make_node("ArgMax", ["scores"], ["class"], axis=1)]
        tensors = [numpy_helper.from_array(np.array(self.WEIGHTS, dtype=np.int8), "weights"),
                   *(numpy_helper.from_array(np.array(value, dtype=np.float32), name) for name, value in scales.items()),
                   *(numpy_helper.from_array(np.array(0, dtype=np.int8), name) for name in ("xz", "wz", "yz"))]
        return helper.make_model(helper.make_graph(
            nodes, "quantized_head", [helper.make_tensor_value_info("features", T.INT8, [1, 2])],
            [helper.make_tensor_value_info("scores", T.INT8, [1, 3]), helper.make_tensor_value_info("class", T.INT64, [1, 1])],
            tensors), ir_version=9, opset_imports=[helper.make_opsetid("", 13)])

    def load(self, model):
        return self.read(importer, model.SerializeToString())

    def check(self, model):
        """The imported graph gives the outputs of the ONNX reference evaluator."""
        ir, reference = self.load(model), ReferenceEvaluator(model)
        for vector in ([0, 0], [-128, -128], [127, 127], [-128, 127], [5, -9], [1, 0]):
            expected = reference.run(None, {"features": np.array([vector], dtype=np.int8)})
            self.assertEqual(importer.evaluate(ir, vector),
                             {name: value.reshape(-1).tolist() for name, value in zip(ir["outputs"], expected, strict=True)})
        return ir

    def test_accepted_graphs_answer_as_the_reference(self):
        self.check(self.graph())
        swapped, row, last = self.graph(), self.graph(), self.graph()
        swapped.graph.node[1].input[:] = ["bias", "products"]
        row.graph.initializer[1].dims[:] = [1, 3]
        last.graph.node[2].attribute[0].i = -1
        last.graph.node[2].attribute.append(helper.make_attribute("select_last_index", 0))
        for model in (swapped, row, last):
            self.check(model)
        # The largest bias that cannot overflow: 128 * (3 + 7) = 1,280.
        edge = self.graph()
        edge.graph.initializer[1].CopyFrom(numpy_helper.from_array(np.array([2**31 - 1281, 0, 0], dtype=np.int32), "bias"))
        self.check(edge)

    def test_requantization_saturates_and_rounds_ties_to_even(self):
        # The reference evaluator wraps around where the ONNX specification says saturate; these values follow the text.
        for shift, scale in ((0, 1.0), (1, 2.0**23), (3, 1.0), (24, 1.0)):
            ir = self.load(self.quantized(shift, scale))
            self.assertEqual(ir["nodes"][0]["attributes"], {"shift": shift})
            for vector in ([0, 0], [-128, -128], [127, 127], [1, 1], [4, 0], [-4, 0], [12, 0], [-1, 3]):
                sums = [sum(x * row[k] for x, row in zip(vector, self.WEIGHTS, strict=True)) for k in range(3)]
                scores = [max(-128, min(127, round(Fraction(value, 2**shift)))) for value in sums]
                self.assertEqual(importer.evaluate(ir, vector), {"scores": scores, "class": [scores.index(max(scores))]})

    def test_files_that_are_no_supported_model(self):
        for raw, reason in ((b"", "input size"), (b"\0" * (importer.INPUT_LIMIT + 1), "input size"),
                            (b"\xff" * 8, "protobuf encoding"), (b"\0" * 8, "protobuf encoding")):
            with self.assertRaisesRegex(ValueError, reason):
                self.read(importer, raw)

    def test_graphs_outside_the_subset(self):
        def node(index, **fields):
            def change(model):
                for name, value in fields.items():
                    getattr(model.graph.node[index], name)[:] = value
            return change

        def attribute(name, value):
            return lambda model: model.graph.node[2].attribute.append(helper.make_attribute(name, value))

        def initializer(index, value, name):
            return lambda model: model.graph.initializer[index].CopyFrom(numpy_helper.from_array(value, name))

        def dims(value, *shape):
            def change(model):
                value(model.graph).type.tensor_type.shape.CopyFrom(helper.make_tensor_type_proto(T.INT8, shape).tensor_type.shape)
            return change

        def element(value, kind):
            return lambda model: setattr(value(model.graph).type.tensor_type, "elem_type", kind)

        def entry(graph):
            return graph.input[0]

        def output(graph):
            return graph.output[0]
        structure, wiring = "unsupported ONNX graph structure", "unsupported (input|output) wiring|invalid ONNX graph"
        matrix, argmax = "constant compatible weights|invalid ONNX graph", "ArgMax requires"
        refusals(self, self.load, self.graph, [
            ("opset 13", lambda m: setattr(m.opset_import[0], "version", 14)),
            ("opset 13", lambda m: m.opset_import.append(helper.make_opsetid("other", 1))),
            ("opset 13", lambda m: setattr(m.opset_import[0], "domain", "other")),
            (structure, lambda m: m.functions.append(helper.make_function(
                "d", "f", ["x"], ["y"], [helper.make_node("Identity", ["x"], ["y"])], [helper.make_opsetid("", 13)]))),
            (structure, lambda m: m.training_info.add()),
            (structure, lambda m: m.graph.sparse_initializer.add()),
            (structure, lambda m: m.graph.ClearField("node")),
            (structure, lambda m: m.graph.node.extend([m.graph.node[0]] * 126)),
            (structure, lambda m: m.graph.input.append(m.graph.input[0])),
            (structure, lambda m: m.graph.ClearField("output")),
            (structure, lambda m: m.graph.initializer.extend([m.graph.initializer[0]] * 127)),
            (structure, lambda m: m.graph.output.extend([m.graph.output[0]] * 127)),
            ("unsupported ONNX operator: other:Add", lambda m: setattr(m.graph.node[1], "domain", "other")),
            ("unsupported ONNX operator: :ArgMin", lambda m: setattr(m.graph.node[2], "op_type", "ArgMin")),
            ("only integer operator attributes", attribute("axis", 1.0)),
            ("tensor type: features", element(entry, T.UINT8)),
            ("tensor type: features|invalid ONNX graph", lambda m: m.graph.input[0].type.tensor_type.ClearField("shape")),
            ("dimension: features", lambda m: setattr(m.graph.input[0].type.tensor_type.shape.dim[1], "dim_param", "n")),
            ("signed INT8", element(entry, T.INT32)), ("signed INT8", dims(entry, 2, 2)), ("signed INT8", dims(entry, 1)),
            ("tensor shape", dims(entry, 1, 0)), ("tensor shape", dims(entry, 1, 16385)), ("tensor shape", dims(entry, 1, 1, 2)),
            ("external tensor data", lambda m: m.graph.initializer[0].external_data.add(key="location", value="../x")),
            ("external tensor data", lambda m: setattr(m.graph.initializer[0], "data_location", T.EXTERNAL)),
            ("unsupported initializer type", initializer(1, np.zeros(3, np.int64), "bias")),
            ("initializer shape", initializer(1, np.zeros((1, 1, 3), np.int32), "bias")),
            ("initializer shape", initializer(1, np.zeros(0, np.int32), "bias")),
            ("initializer shape", initializer(1, np.zeros(16385, np.int32), "bias")),
            ("invalid ONNX graph", node(2, output=["class", "more"])),
            ("initializer payload|invalid ONNX graph", lambda m: setattr(m.graph.initializer[1], "raw_data", b"\0" * 11)),
            ("redefines features|invalid ONNX graph", initializer(1, np.zeros(3, np.int32), "features")),
            ("nonfinite", lambda m: m.graph.initializer.append(numpy_helper.from_array(np.array(np.inf, np.float32), "inf"))),
            (wiring, node(1, input=["products"])), (wiring, node(1, input=["products", "absent"])),
            (wiring, node(1, output=["weights"])),
            (matrix, node(0, input=["weights", "features"])), (matrix, node(0, input=["features", "features"])),
            (matrix, node(0, input=["features", "bias"])), (matrix, node(0, input=["bias", "weights"])),
            (matrix, initializer(0, np.zeros((3, 3), np.int8), "weights")),
            (matrix, initializer(0, np.zeros(2, np.int8), "weights")),
            (matrix, initializer(0, np.zeros((2, 3), np.int32), "weights")),
            # A zero point changes the products, so it must not be passed over.
            *((wiring, lambda m, inputs=inputs: (m.graph.initializer.append(numpy_helper.from_array(np.array(1, np.int8), "zero")),
                                                 node(0, input=["features", "weights", *inputs])(m)))
              for inputs in (["zero"], ["", "zero"])),
            ("constant broadcast bias", node(1, input=["products", "products"])),
            ("constant broadcast bias", node(1, input=["bias", "bias"])),
            ("constant broadcast bias", initializer(1, np.zeros(1, np.int32), "bias")),
            ("constant broadcast bias", initializer(1, np.zeros(3, np.int8), "bias")),
            ("overflow the INT32", initializer(1, np.array([2**31 - 1280, 0, 0], np.int32), "bias")),
            ("overflow the INT32", initializer(1, np.array([0, 1279 - 2**31, 0], np.int32), "bias")),
            (argmax, attribute("select_last_index", 1)), (argmax, node(2, input=["features"])),
            (argmax, node(2, input=["weights"])),
            (argmax, lambda m: m.graph.node[2].attribute.__delitem__(0)),
            (argmax, lambda m: setattr(m.graph.node[2].attribute[0], "i", 0)),
            (argmax, lambda m: setattr(m.graph.node[2].attribute[1], "i", 2)),
            ("missing or duplicate graph output", lambda m: m.graph.output.append(m.graph.output[0])),
            ("missing or duplicate graph output|invalid ONNX graph", lambda m: setattr(m.graph.output[0], "name", "absent")),
            ("differs from inferred type", dims(output, 1, 4)), ("differs from inferred type", element(output, T.INT64)),
        ])
        def wide(model):
            """INT32 sums as the input of a second product with weights of a fitting shape."""
            model.graph.initializer.append(numpy_helper.from_array(np.ones((3, 2), np.int8), "square"))
            model.graph.node.append(helper.make_node("MatMulInteger", ["logits", "square"], ["more"]))

        def narrow(first, second):
            """One feature, so that [1, 1] fits on both sides of a product."""
            def change(model):
                dims(entry, 1, 1)(model)
                initializer(0, np.ones((1, 3), np.int8), "weights")(model)
                model.graph.initializer.append(numpy_helper.from_array(np.ones((1, 1), np.int8), "one"))
                model.graph.node.append(helper.make_node("MatMulInteger", [first, second], ["more"]))
            return change

        def twice(model):
            """The class index of a class index."""
            model.graph.node[2].attribute[1].i = 1
            model.graph.output[1].type.tensor_type.shape.dim.add(dim_value=1)
            model.graph.node.append(helper.make_node("ArgMax", ["class"], ["more"], axis=1))
        refusals(self, self.load, self.graph, [(matrix, wide), (matrix, narrow("features", "features")),
                                               (matrix, narrow("one", "weights")), (argmax, twice)])
        fits = self.graph()
        narrow("features", "one")(fits)
        self.load(fits)
        attributes = helper.make_attribute("axis", 1)
        for index, reason in ((0, "constant compatible weights|invalid ONNX"), (1, "constant broadcast bias|invalid ONNX")):
            refusals(self, self.load, self.graph, [(reason, lambda m: m.graph.node[index].attribute.append(attributes))])

    def test_requantization_outside_the_subset(self):
        def constant(name, value, dtype):
            def change(model):
                item, = (item for item in model.graph.initializer if item.name == name)
                item.CopyFrom(numpy_helper.from_array(np.array(value, dtype=dtype), name))
            return change

        scales, zeros, supported = "constant scalar FLOAT", "zero points of zero", "powers of two in the supported range"
        refusals(self, self.load, self.quantized, [
            *((scales, constant(name, [1.0], np.float32)) for name in ("xs", "ws", "ys")),
            (scales, constant("xs", 1, np.int32)), (scales, lambda m: m.graph.node[0].input.__setitem__(1, "features")),
            *((supported, constant("ys", value, np.float32)) for value in (3.0, 0.0, -4.0, 2.0**25, 2.0**-25)),
            *((zeros, constant(name, 1, np.int8)) for name in ("xz", "wz", "yz")),
            (zeros, constant("yz", 0, np.int32)), (zeros, constant("yz", [0], np.int8)),
            ("shift outside 0..24", constant("ys", .25, np.float32)),
            ("shift outside 0..24", constant("ys", 2.0**24, np.float32)),
        ])

    def test_an_input_vector_that_is_no_int8_window(self):
        ir = self.load(self.graph())
        for vector in ([1], [1, 2, 3], [128, 0], [0, -129], [True, 0], [1.0, 0]):
            with self.assertRaisesRegex(ValueError, "invalid INT8 feature vector"):
                importer.evaluate(ir, vector)
        ir["nodes"][0]["op"] = "Relu"
        with self.assertRaisesRegex(ValueError, "unsupported imported operator"):
            importer.evaluate(ir, [0, 0])


@unittest.skipUnless(onnx, "FaultCC ONNX environment required")
class LowerTests(unittest.TestCase):
    # The generated C of these runs passed FaultSim and two RTL boots: a requantized head, and each pass on and off.
    RUNS = {"k3-cc-v1-20261207T131012Z-5097b9e7": ("k3-cc-quant-20261204T092326Z-ff56075f/quantized_head", {}),
            "k3-cc-v1-20261207T125443Z-2580e588": ("k3-cc-import-20261207T125434Z-758026dd/internal-zero-bias", {"fold_zeros": True}),
            "k3-cc-v1-20261207T125443Z-42f6843b": ("k3-cc-import-20261207T125434Z-758026dd/internal-zero-bias", {}),
            "k3-cc-v1-20261207T123835Z-2d8ac8ae": ("k3-cc-import-20261207T123828Z-fda5581e/dead-operation", {}),
            "k3-cc-v1-20261207T123835Z-2ea98f4c": ("k3-cc-import-20261207T123828Z-fda5581e/dead-operation", {"eliminate_dead": False})}

    def ir(self, run):
        return importer.import_model(ROOT / "evidence" / f"{self.RUNS[run][0]}.onnx")

    def test_generated_programs_are_those_that_ran_on_the_rtl(self):
        for run, (_, options) in self.RUNS.items():
            with self.subTest(run=run):
                code, plan = lower_c.lower(self.ir(run), **options)
                self.assertEqual(code.encode("ascii"), (ROOT / "evidence" / run / "lowered.c").read_bytes())
                recorded = json.loads((ROOT / "evidence" / run / "receipt.json").read_bytes())["lowering"]
                self.assertEqual({key: plan[key] for key in recorded}, recorded)

    def test_only_a_zero_bias_inside_the_graph_is_dropped(self):
        folder = ROOT / "evidence/k3-cc-import-20261207T125434Z-758026dd"
        zero = importer.import_model(folder / "internal-zero-bias.onnx")
        kept = [importer.import_model(folder / "internal-nonzero-bias.onnx"), deepcopy(zero), deepcopy(zero)]
        kept[1]["outputs"] = ["biased", "class"]                         # the sum itself is an output
        kept[2]["tensors"]["weights"]["constant"] = [0] * 4              # products with zero weights are no bias
        kept[2]["tensors"]["bias"]["constant"] = [0, 1]
        kept[2]["outputs"] = ["class"]
        self.assertEqual(lower_c.lower(zero, fold_zeros=True)[1]["zero_bias_nodes_removed"], 1)
        for ir in kept:
            plan = lower_c.lower(ir)
            self.assertEqual(lower_c.lower(ir, fold_zeros=True), plan)
            self.assertEqual(plan[1]["zero_bias_nodes_removed"], 0)

    def test_a_class_index_that_keeps_its_axis(self):
        ir = self.ir("k3-cc-v1-20261207T131012Z-5097b9e7")
        ir["nodes"] = [ir["nodes"][0], {**ir["nodes"][2], "inputs": ["activation"], "attributes": {"axis": 1}}]     # INT8 scores
        ir["outputs"], ir["tensors"]["class"]["shape"] = ["class"], [1, 1]
        self.assertEqual(lower_c.lower(ir)[1]["output_elements"], 1)
        with self.assertRaisesRegex(ValueError, "allocation mode"):
            lower_c.lower(ir, "other")

    def test_a_graph_that_a_pass_damaged_is_refused(self):
        def tensor(name, **fields):
            return lambda ir: ir["tensors"][name].update(fields)

        def node(index, **fields):
            return lambda ir: ir["nodes"][index].update(fields)
        dependency, matrix = "invalid typed IR dependency", "matrix shape or type"
        bias, argmax = "bias shape or type", "argmax shape or type"
        # features [1, 2] -> products -> biased [1, 2] -> class [1]; the outputs are products and class
        refusals(self, lower_c.lower, lambda: self.ir("k3-cc-v1-20261207T125443Z-42f6843b"), [
            (dependency, lambda ir: ir["nodes"].reverse()), (dependency, node(1, output="products")),
            (dependency, node(1, output="absent")),
            (dependency, lambda ir: (node(1, output="products")(ir), node(2, inputs=["products"])(ir))),
            *((matrix, tensor("weights", **fields)) for fields in ({"dtype": "i32"}, {"shape": [4]}, {"shape": [1, 2]}, {"shape": [2, 3]})),
            *((matrix, tensor("features", **fields)) for fields in ({"dtype": "i32"}, {"shape": [2]}, {"shape": [1, 3]})),
            (matrix, node(0, inputs=["features", "features"])), (matrix, tensor("products", dtype="i8")),
            *((bias, tensor("bias", **fields)) for fields in ({"dtype": "i8"}, {"shape": [1]})),
            (bias, tensor("biased", dtype="i8")), (bias, tensor("biased", shape=[1, 3])), (bias, node(1, inputs=["products", "products"])),
            (argmax, tensor("class", dtype="i32")), (argmax, tensor("class", shape=[1, 1])),
            ("unsupported typed IR operation", node(2, op="ArgMin")),
            ("undefined output", lambda ir: ir["nodes"].pop(2)),
        ])
        def shift(value):
            return lambda ir: ir["nodes"][0]["attributes"].update(shift=value)
        refusals(self, lower_c.lower, lambda: self.ir("k3-cc-v1-20261207T131012Z-5097b9e7"), [
            ("requantization shift", shift(-1)), ("requantization shift", shift(25)),
            ("requantization shift", lambda ir: ir["nodes"][0]["attributes"].clear())])

    def test_the_stack_has_a_limit(self):
        for classes, fits in ((63, True), (64, False)):              # products, logits and the class: 4 * (2 * 63 + 1) bytes
            with tempfile.TemporaryDirectory() as folder:
                path = Path(folder) / "head.onnx"
                path.write_bytes(classifier(np.ones((2, classes), np.int8), np.ones(classes, np.int32)).SerializeToString())
                ir = importer.import_model(path)
            if fits:
                self.assertEqual(lower_c.lower(ir, "sequential")[1]["temporary_stack_bytes"], 508)
                continue
            with self.assertRaisesRegex(ValueError, "stack budget"):
                lower_c.lower(ir, "sequential")
            self.assertEqual(lower_c.lower(ir)[1]["temporary_stack_bytes"], 512)


def native_model(head="flat"):
    """Three small convolutions, 8 samples -> 2 frames of 2 channels, and a head with three classes."""
    strides = (2, 1, 2)
    shapes = [{"cin": 2 if i else 1, "cout": 2, "k": 2, "s": stride} for i, stride in enumerate(strides)]
    convs = [{**shape, "weight": [[[1, -1]] * shape["cin"], [[2, 0]] * shape["cin"]], "bias": [0, 5], "M": 3, "shift": 2}
             for shape in shapes]
    fan_in = 2 if head == "gap" else 4
    return {"format": native.FORMAT, "classes": ["a", "b", "c"], "convs": convs,
            "arch": {"head": head, "window": 8, "hidden": 2, "classes": 3, "convs": shapes},
            "fc1": {"input": "frame_sum" if head == "gap" else "frames", "fan_in": fan_in,
                    "weight": [[1] * fan_in, [-1] * fan_in], "bias": [0, 0], "M": 1, "shift": 1},
            "fc2": {"weight": [[1, 0], [0, 1], [1, 1]], "bias": [0, 0, -7]}}


def answer(model, samples):
    """Logits by the definition of the format, on the text of the model: tap 0 is the newest sample."""
    def affine(layer, row, bias, values):
        total = bias + sum(weight * value for weight, value in zip(row, values, strict=True))
        if "M" not in layer:
            return total
        return max(0, min(127, (total * layer["M"] + (1 << layer["shift"] - 1)) >> layer["shift"]))

    frames = [[sample] for sample in samples]
    for layer in model["convs"]:
        history = [[0] * layer["cin"]] * (layer["k"] - layer["s"]) + frames
        windows = [history[at:at + layer["k"]][::-1] for at in range(0, len(frames), layer["s"])]
        frames = [[affine(layer, sum(kernel, []), bias, [tap[lane] for lane in range(layer["cin"]) for tap in window])
                   for kernel, bias in zip(layer["weight"], layer["bias"], strict=True)] for window in windows]
    values = [sum(lane) for lane in zip(*frames)] if model["arch"]["head"] == "gap" else sum(frames, [])
    for layer in (model["fc1"], model["fc2"]):
        values = [affine(layer, row, bias, values) for row, bias in zip(layer["weight"], layer["bias"], strict=True)]
    return values


class NativeModelTests(Files):
    def load(self, model):
        return self.read(native, json.dumps(model).encode())

    def test_models_outside_the_format(self):
        def put(value, *path):
            def change(model):
                for key in path[:-1]:
                    model = model[key]
                model[path[-1]] = value
            return change

        def layer(key, value, index=0):
            """The same wrong shape in the layer and in the architecture that describes it."""
            def change(model):
                model["convs"][index][key] = model["arch"]["convs"][index][key] = value
            return change
        metadata = "head metadata disagrees"
        limit = 2**31 - 128 * 2                      # conv0 filter 0 has weights 1 and -1
        refusals(self, self.load, native_model, [
            ("format or head", put("faultv2-int8-causal-conv1d-v1", "format")), ("format or head", put("max", "arch", "head")),
            ("three Conv1D", lambda m: m["convs"].pop()), ("three Conv1D", lambda m: m["arch"]["convs"].pop()),
            *((f"model {label}$", put(value, "arch", key)) for key, label, high in (
                ("window", "window", 16384), ("hidden", "hidden width", 64), ("classes", "classes", 64))
              for value in (0, high + 1, True, 2.0, "2", None)),
            *(("differs from its weights", put(9, "arch", "convs", 1, key)) for key in ("cin", "cout", "k", "s")),
            ("differs from its weights", layer("cin", 2)), ("differs from its weights", layer("cin", 1, 1)),
            *((f"model {label}$", layer(key, value)) for key, label in (("cout", "channels"), ("k", "taps"))
              for value in (0, 65, True)),
            ("stride", layer("s", 0)), ("stride", layer("s", 3)),
            *(("convolution filter count", put(value, "convs", 0, "weight")) for value in ([[[1, 1]]], {"0": 1, "1": 2})),
            *(("convolution channel count", put(value, "convs", 0, "weight", 0)) for value in ([], [[1, 1]] * 2, {"0": [1, 1]})),
            *(("model tap", put(value, "convs", 0, "weight", 0, 0)) for value in ([1], [1, 1, 1], [1, 128], [-129, 1], [1, True], "ab")),
            ("model bias", put([0], "convs", 0, "bias")), ("model bias", put([0, 2**31], "convs", 0, "bias")),
            ("model bias", put([0, -2**31 - 1], "convs", 0, "bias")),
            *(("can exceed INT32", put(value, "convs", 0, "bias", 0)) for value in (limit, -limit)),
            *((f"model {label}$", put(value, name, *rest, key)) for name, *rest in (("convs", 2), ("fc1",))
              for key, label, high in (("M", "multiplier", 32767), ("shift", "shift", 31)) for value in (0, high + 1, 1.0)),
            ("not aligned", put(6, "arch", "window")),
            ("filter count", put([[1] * 4], "fc1", "weight")), ("filter count", put({"0": 1, "1": 2}, "fc1", "weight")),
            ("model weight", put([1] * 3, "fc1", "weight", 0)), ("model weight", put([1, 1, 1, 128], "fc1", "weight", 0)),
            ("model weight", put([1, 1, 1], "fc2", "weight", 0)), ("filter count", put([[1, 1]] * 2, "fc2", "weight")),
            (metadata, put("frame_sum", "fc1", "input")), (metadata, put(3, "fc1", "fan_in")),
            *((metadata, put(value, "classes")) for value in ("abc", ["a", "b"], ["a", "b", 3], ["a", "b", ""], ["a", "b", "a"], ["a", "b", "c", "a"])),
            ("malformed native model", lambda m: m.pop("fc2")), ("malformed native model", put(5, "convs", 1)),
        ])
        # The two heads read other features, and a sum over frames reaches further than one frame.
        refusals(self, self.load, lambda: native_model("gap"), [
            (metadata, put("frames", "fc1", "input")), (metadata, put(4, "fc1", "fan_in")),
            ("can exceed INT32", put(2**31 - 127 * 2 * 2, "fc1", "bias", 0))])
        for head, bias in (("flat", 2**31 - 1 - 127 * 4), ("gap", 2**31 - 1 - 127 * 2 * 2)):
            model = native_model(head)
            put(limit - 1, "convs", 0, "bias", 0)(model)
            put(bias, "fc1", "bias", 0)(model)
            ir = self.load(model)
            self.assertEqual((ir["head"], ir["frames"], ir["stride"], ir["input_window"]), (head, 2, 4, 8))
            self.assertEqual(ir["convs"][1]["weights"], [[1, 1, -1, -1], [2, 2, 0, 0]])      # both lanes of each tap

    def test_files_that_are_no_model(self):
        for raw, reason in ((b" " * ((1 << 20) + 1), "exceeds size limit"), (b"{", ""), (b"[]", "malformed"), (b"null", "malformed"),
                            (b"[" * 100000, ""), (b'{"arch": 1, "arch": 2}', "")):
            with self.assertRaisesRegex(ValueError, reason):
                self.read(native, raw)

    def test_memory_limits_are_exact(self):
        plan = {"scratch_weight_bytes": 40, "workspace_bytes": 60, "weight_and_bias_bytes": 140, "parameter_dmem_bytes": 100,
                "output_elements": 3}
        fits = native.check_target_memory(plan, 100, 1024 + 116)
        self.assertEqual((fits["scratch"]["remaining"], fits["dmem"]["unassigned_bytes"], fits["minimum_fits"]), (0, 0, True))
        for scratch, dmem, reason in ((99, 4096, "scratch SRAM"), (4096, 1024 + 115, "target DMEM")):
            with self.assertRaisesRegex(ValueError, reason):
                native.check_target_memory(plan, scratch, dmem)
            self.assertFalse(native.check_target_memory(plan, scratch, dmem, strict=False)["minimum_fits"])


@unittest.skipUnless(onnx, "FaultCC ONNX environment required")
class NativeGraphTests(Files):
    """The canonical ONNX form of a native network; tests/test_cc_depthwise.py checks its answers."""

    def load(self, model):
        return self.read(native_onnx, model.SerializeToString())

    def graph(self):
        return fixture(0)[0]                        # conv0 plain, conv1 depthwise Conv, conv2 depthwise ConvInteger

    def test_both_heads_answer_as_the_format_says(self):
        for head in ("flat", "gap"):
            model = native_model(head)
            ir = self.read(native, json.dumps(model).encode())
            graph = native_onnx.export_model(ir)
            self.assertEqual({**self.load(graph), "source_sha256": ir["source_sha256"]}, ir)
            reference, seen = ReferenceEvaluator(graph), set()
            for samples in ([0] * 8, [127, -128] * 4, [-128, 127] * 4, [3, 1, -4, 1, 5, -9, 2, 6], list(range(-60, 100, 20))):
                logits, index = reference.run(None, {"samples": np.array([[samples]], dtype=np.int8)})
                self.assertEqual(logits[0].tolist(), answer(model, samples))
                self.assertEqual(index[0], int(np.argmax(logits[0])))
                seen.add(tuple(logits[0].tolist()))
            self.assertGreater(len(seen), 3)

    def test_files_that_are_no_supported_model(self):
        for raw, reason in ((b"", "size outside"), (b"\0" * ((1 << 20) + 1), "size outside"), (b"\xff" * 8, "malformed")):
            with self.assertRaisesRegex(ValueError, reason):
                self.read(native_onnx, raw)

    def test_graphs_outside_the_canonical_form(self):
        def tensor(name, value, dtype=np.int64):
            def change(model):
                item, = (item for item in model.graph.initializer if item.name == name)
                item.CopyFrom(numpy_helper.from_array(np.asarray(value, dtype=dtype), name))
            return change

        def attribute(index, name, value):
            def change(model):
                node, = (node for node in model.graph.node if node.name == f"conv{index}")
                kept = [item for item in node.attribute if item.name != name]
                node.ClearField("attribute")
                node.attribute.extend(kept + ([] if value is None else [helper.make_attribute(name, value)]))
            return change

        def dims(*shape):
            def change(model):
                model.graph.input[0].type.tensor_type.shape.CopyFrom(helper.make_tensor_type_proto(T.INT8, shape).tensor_type.shape)
            return change
        container, duplicate, shape = "unsupported native ONNX container", "duplicate native ONNX", "fixed INT8 .1, 1, window. shape"
        causal, depthwise, exact = "one stride and causal pads", "depthwise requires group", "outside the canonical exact form"
        refusals(self, self.load, self.graph, [
            (container, lambda m: m.functions.append(helper.make_function(
                "d", "f", ["x"], ["y"], [helper.make_node("Identity", ["x"], ["y"])], [helper.make_opsetid("", 13)]))),
            (container, lambda m: m.training_info.add()), (container, lambda m: m.graph.sparse_initializer.add()),
            (container, lambda m: m.graph.ClearField("node")), (container, lambda m: m.graph.node.extend([m.graph.node[0]] * 128)),
            (container, lambda m: m.graph.input.append(m.graph.input[0])), (container, lambda m: m.graph.output.pop()),
            (container, lambda m: m.graph.initializer.extend([m.graph.initializer[0]] * 64)),
            (container, lambda m: setattr(m.opset_import[0], "version", 14)),
            (duplicate, lambda m: m.graph.node.append(m.graph.node[0])),
            (duplicate, lambda m: m.graph.initializer.append(m.graph.initializer[0])),
            (shape, lambda m: setattr(m.graph.input[0].type.tensor_type, "elem_type", T.UINT8)),
            *((shape, dims(*wrong)) for wrong in ((1, 8), (1, 1, "n"), (2, 1, 8), (1, 2, 8), (1, 1, 0), (1, 1, 16385), (1, 1, 1, 8))),
            ("oversized initializer", tensor("conv0_bias", np.zeros((1, 1, 1, 2)))),
            ("unsupported initializer type", tensor("conv0_bias", np.zeros((1, 2, 1)), np.float32)),
            ("external tensor data", lambda m: setattr(m.graph.initializer[0], "data_location", T.EXTERNAL)),
            ("initializer payload", lambda m: setattr(m.graph.initializer[0], "raw_data", b"1")),
            ("malformed native ONNX graph", lambda m: m.ClearField("metadata_props")),
            *(("must be a power of two", tensor("fc1_divisor", value)) for value in (1, 0, -2, 3)),
            *((causal, attribute(1, name, value)) for name, value in (
                ("strides", None), ("strides", [0]), ("strides", [4]), ("strides", [2, 2]), ("strides", 2), ("pads", None),
                ("pads", [0, 1]), ("pads", [1]))),
            ("unsupported convolution attributes", attribute(1, "dilations", [1])),
            ("unsupported convolution attributes", lambda m: next(
                n for n in m.graph.node if n.name == "conv1").attribute.append(helper.make_attribute("group", 2))),
            ("expected 1-D", tensor("conv1_weights", np.zeros((2, 3)), np.int8)),
            ("expected 1-D", lambda m: setattr(next(n for n in m.graph.node if n.name == "conv1"), "op_type", "ConvTranspose")),
            ("Conv requires depthwise group", attribute(1, "group", None)),
            (depthwise, attribute(1, "group", 1)), (depthwise, attribute(1, "group", [2])),
            (depthwise, tensor("conv1_weights", np.zeros((4, 1, 3)), np.int8)),
            (depthwise, tensor("conv1_weights", np.zeros((2, 2, 3)), np.int8)),
            (depthwise, lambda m: (tensor("conv1_weights", np.zeros((2, 1, 65)), np.int8)(m), attribute(1, "pads", [63, 0])(m))),
            (exact, lambda m: setattr(m.graph.node[-1].attribute[0], "i", 0)), (exact, tensor("relu_cap", 126)),
        ])


if __name__ == "__main__":
    unittest.main()
