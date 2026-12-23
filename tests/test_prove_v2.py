"""The proof for all inputs (fv v2 prove): its rules, recorded images, and images with a fault put in.

A rule is checked against the CPU model for many values of its symbols, not only for the stream that ran.
"""
from importlib.util import find_spec
import json
from pathlib import Path
import random
import sys
import tempfile
from types import SimpleNamespace
import unittest
import unittest.mock

try:
    import numpy as np
except ModuleNotFoundError:
    raise unittest.SkipTest("numpy is not installed in this interpreter") from None

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), *(str(ROOT / "packages" / name) for name in ("fault-cc", "fault-sim", "fault-nn"))]
import fv  # noqa: E402
from core import alu  # noqa: E402
from custom import MASK, execute_custom, signed  # noqa: E402
import native  # noqa: E402
import proof_terms  # noqa: E402
import prove_v2  # noqa: E402
import stream_v2  # noqa: E402

RUN = ROOT / "evidence/k7-v2-nn-20261223T094515Z-ba8ad617"
MODELS = ROOT / "evidence/k8-scenario-b-onnx-20261207T123622Z-da4c8ddb"
NAMES = ("add", "sll", "slt", "sltu", "xor", "srl", "or", "and")


def machine(name, x, y):
    """The result of the CPU model for two words."""
    if name in ("sub", "sra"):
        return x - y & MASK if name == "sub" else signed(x, 32) >> (y & 31) & MASK
    if name in proof_terms.PRODUCTS:
        a = x if name == "mulhu" else signed(x, 32)
        b = y if name in ("mulhu", "mulhsu") else signed(y, 32)
        return (a * b if name == "mul" else a * b >> 32) & MASK
    return execute_custom("RQNT8", x, y, 0) & MASK if name == "rqnt8" else alu(NAMES.index(name), x, y) & MASK


class RuleTests(unittest.TestCase):
    def value(self, terms, term, inputs):
        """A term as a word when the input symbols have these values; every other symbol follows from its definition."""
        def number(symbol):
            definition = terms.definition[symbol]
            if definition[0] == "input":
                return inputs[symbol]
            if definition[0] == "floor":
                return total(definition[1], definition[2]) + definition[3] >> 32
            result = signed(execute_custom("RQNT8", total(*definition[:2]) + definition[2] & MASK, definition[3], 0), 8)
            return max(result, 0) if definition[4] else result

        def total(symbols, factors):
            return sum(f * number(s) for s, f in zip(memoryview(symbols).cast("q"), memoryview(factors).cast("q")))
        if type(term) is int:
            return term & MASK
        if type(term) is proof_terms.Lanes:
            return term.known + sum((number(s) & 255) << 8 * i for i, s in enumerate(term.symbols) if s)
        if type(term) is proof_terms.Function:
            base = terms.variables[term.variable][0]
            point = base.constant + sum(f * number(s) for s, f in base.terms.items())
            return int(terms.table(term.node, np.array([point], dtype=np.int64))[0]) & MASK
        return term.constant + sum(f * number(s) for s, f in term.terms.items()) & MASK

    def test_every_rule_agrees_with_the_cpu_for_many_inputs(self):
        rng, used = random.Random(20261222), dict.fromkeys((*NAMES, "sub", "sra", *proof_terms.PRODUCTS, "rqnt8"), 0)
        for _ in range(3000):
            terms = proof_terms.Terms()
            ranges = [rng.choice([(-128, 127), (0, 127), (0, 1), (-5, 90)]) for _ in range(3)]
            symbols = [terms.symbol(("input", i), low, high, rng.randint(low, high)) for i, (low, high) in enumerate(ranges)]

            def word():
                kind = rng.randrange(5)
                if kind == 0:
                    return rng.choice([rng.getrandbits(32), rng.randrange(40), 0xFF << 8 * rng.randrange(4), 31, 24, 0])
                if kind == 1:
                    lanes = [rng.choice([0, *symbols]) for _ in range(4)]
                    known = sum(rng.randrange(256) << 8 * i for i, symbol in enumerate(lanes) if not symbol)
                    return terms.packed(lanes, known)
                factor = rng.choice([1, 1 << 8 * rng.randrange(4), 1 << 24, rng.randint(-90000, 90000), 1 << rng.randrange(33)])
                chosen = rng.sample(symbols, rng.randint(1, 3))
                term = proof_terms.Linear({s: factor * rng.choice([1, 1, -3, 7]) for s in chosen},
                                          rng.choice([0, 0, rng.randint(-1 << 33, 1 << 33), factor * rng.randint(-9, 9)]))
                return terms.word(terms.linear(term))
            operands, steps = [word(), word()], []
            for _ in range(3):
                name = rng.choice(list(used))
                x, y = rng.choice(operands), rng.choice([rng.choice(operands), rng.getrandbits(32), 31, 24, 8])
                try:
                    result = terms.operate(name, x, y)
                except proof_terms.Unsupported:
                    continue
                steps.append((name, x, y, result))
                operands.append(result)
            points = [[rng.randint(*pair) for pair in ranges] for _ in range(6)] + [[r[0] for r in ranges], [r[1] for r in ranges]]
            for point in points:
                inputs = dict(zip(symbols, point))
                for name, x, y, result in steps:
                    try:
                        x, y, result = (self.value(terms, item, inputs) for item in (x, y, result))
                    except proof_terms.Unsupported:         # a sum of more than 62 bits ends a proof
                        continue
                    self.assertEqual(result, machine(name, x, y), (name, hex(x), hex(y)))
                    used[name] += 1
        self.assertGreater(min(used.values()), 1000, used)

    def test_arrays_and_the_rounding_rule(self):
        rng = np.random.default_rng(3)
        words = rng.integers(0, 1 << 32, (2, 4000))
        words[:, ::7] = rng.choice([0, 1, 31, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFF], (2, len(words[0, ::7])))
        for name in (*NAMES, "sub", "sra", *proof_terms.PRODUCTS, "rqnt8"):
            result = proof_terms.ARRAYS[name](*words)
            for x, y, got in zip(*words.tolist(), np.asarray(result, dtype=np.int64).tolist()):
                self.assertEqual(got & MASK, machine(name, x, y), (name, hex(x), hex(y)))
        for shift in range(1, 32):
            values, multiplier = rng.integers(-(1 << 31), 1 << 31, 60), int(rng.integers(1, 1 << 15))
            for relu, rule in enumerate((stream_v2.rqnt8, stream_v2.relu_rq)):
                self.assertEqual(proof_terms.contract(values, multiplier, shift, relu).tolist(),
                                 [rule(value, multiplier, shift) for value in values.tolist()])

    def test_values_that_only_look_the_same(self):
        terms = proof_terms.Terms()
        wide, byte = terms.symbol(("input", 0), 0, 300, 256), terms.symbol(("input", 1), 0, 127, 5)
        self.assertIsNone(terms.byte(proof_terms.Linear({wide: 1})))                        # does not fit a byte
        self.assertEqual(terms.byte(proof_terms.Linear({byte: 1})), byte)
        packed = proof_terms.Linear({byte: 1}, 128)                                        # the top bit of the same byte is set
        self.assertIs(terms.lanes(packed), packed)
        huge = proof_terms.Linear({byte: 1 << 40})
        with self.assertRaises(proof_terms.Unsupported):
            terms.table(terms.node("sum", 0, (1 << 60, 0)), np.array([5]))
        self.assertEqual(terms.limits(huge), (0, 127 << 40))


@unittest.skipUnless(find_spec("onnx"), "FaultCC ONNX environment required")
class ImageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.target = json.loads((RUN / "receipt.json").read_text(encoding="utf-8"))["target"]
        cls.entry, cls.manifest = fv.staged_v2_target(cls.target, True)

    def recorded(self, case, variant, epoch_at=None):
        addresses, words = ([int(word, 16) for word in (RUN / case / name).read_text().split()]
                            for name in ("load_addr.hex", "load_word.hex"))
        ir = fv.native_model(MODELS / case.split("-")[0] / "model.onnx")
        return ir, {"variant": variant, "hop": 64, "epoch_at": epoch_at}, list(zip(addresses, words, strict=True))

    def test_recorded_images_are_proven(self):
        for case, variant, epoch_at, hops in (("pu3_flat", "state", None, None), ("pu3_gap", "state", None, 3),
                                              ("pu3_gap-fast_gap", "fast_gap", None, 5), ("pu3_flat-dense", "dense", None, 3),
                                              ("pu3_gap-epoch", "epoch", 21, 23)):
            with self.subTest(case=case):
                ir, image, loads = self.recorded(case, variant, epoch_at)
                report, stream = prove_v2.prove(ir, image, loads, self.manifest, hops)
                self.assertEqual((report["result"], stream), ("PROVEN", None), report)
                self.assertEqual(report["hops"], hops or 35)
                self.assertEqual(report["class_orders"], 4 * report["hops"])
                rounding = [(row["multiplier"], row["shift"], row["accumulators_checked"]) for row in report["software_rounding"]]
                software = variant in ("state", "epoch") and "gap" in case
                self.assertEqual({row[:2] for row in rounding}, {(21370, 24)} if software else set())
                self.assertGreater(sum(row[2] for row in rounding), 10**6 if software else -1)

    def test_random_networks_with_other_machine_code(self):
        for name, case in json.loads((ROOT / "tests/data/prove_v2_images.json").read_text()).items():
            with self.subTest(case=name, why=case["why"]):
                words = {int(addr, 16): int(word, 16) for addr, word in (item.split(":") for item in case["loads"].split())}
                spaces = {"imem": 4096, "dmem": 4096, "scratchpad": 1024}
                bases = {space: int(self.manifest["abi"]["memory_map"][space][0], 16) for space in spaces}
                loads = [(base + 4 * i, words.pop(base + 4 * i, 0)) for space, base in bases.items() for i in range(spaces[space])]
                self.assertEqual((len(loads), words), (case["words"], {}))
                self.assertEqual(fv.sha("".join(f"{a:08x} {w:08x}\n" for a, w in loads).encode()), case["image"]["load_sha256"])
                ir = native.parse(case["model"], "0" * 64)
                report, _ = prove_v2.prove(ir, case["image"], loads, self.manifest, case["hops"])
                self.assertEqual((report["result"], report["software_rounding"] != []), ("PROVEN", ir["head"] == "gap"), report)
                hop, hops = case["image"]["hop"], case["hops"]          # a neuron that is not zero for a random stream
                values = [row for *_, row in stream_v2.stream(ir, random.Random(1).choices(range(-128, 128), k=hop * hops), hop)]
                hidden = max(range(len(values[0])), key=lambda i: sum(row[i] > 0 for row in values))
                worse = json.loads(json.dumps(case["model"]))           # the same image for a model with another weight
                worse["fc2"]["weight"][0][hidden] += 1 if worse["fc2"]["weight"][0][hidden] < 0 else -1
                report, stream = prove_v2.prove(native.parse(worse, "0" * 64), case["image"], loads, self.manifest, hops)
                self.assertEqual((report["result"], stream is None), ("DIFFERS", False), report)

    def test_faults_in_the_image_are_never_proven_harmless(self):
        ir, image, loads = self.recorded("pu3_gap-fast_gap", "fast_gap")
        rng, results = random.Random(11), []
        with unittest.mock.patch.object(prove_v2, "rounding_agrees", lambda ir: True):
            for i in range(60):
                bad = list(loads)
                at = rng.randrange(0x100) if i % 2 else rng.randrange(4096, 4096 + 0x2E0)
                bad[at] = loads[at][0], loads[at][1] ^ 1 << rng.randrange(32)
                report, stream = prove_v2.prove(ir, image, bad, self.manifest, 2, limit=100_000)
                results.append(report["result"])
                if report["result"] == "PROVEN":
                    self.assertIsNone(prove_v2.counterexample(ir, image, bad, self.manifest, 2, 100_000,
                                                              prove_v2.random_streams(128, 8)))
                elif report["result"] == "DIFFERS":
                    found = report["counterexample"]
                    got = prove_v2.simulated(bad, self.manifest, stream, 200_000).output[5 * found["hop"]:5 * found["hop"] + 5]
                    self.assertEqual([f"{word:08x}" for word in got], found["got"])
                    self.assertNotEqual(found["got"], found["expected"])
        self.assertGreater(results.count("DIFFERS"), 30, results)

    def test_a_weight_that_changes_one_rounding_is_found(self):
        ir, image, loads = self.recorded("pu3_gap-fast_gap", "fast_gap")
        bad = [(addr, word ^ 1 << 19 if addr == 0x100008B8 else word) for addr, word in loads]
        report, stream = prove_v2.prove(ir, image, bad, self.manifest, 4)
        self.assertEqual(report["result"], "DIFFERS", report)
        self.assertIn("another function of the input", report["reason"])

    def test_the_reference_in_blocks_is_the_reference_in_one_piece(self):
        ir, image, loads = self.recorded("pu3_flat", "state")
        tracer = prove_v2.Tracer(ir, image, loads, self.manifest, 40)
        whole = [prove_v2.name(term) if type(term) is not int else term for logits, _ in tracer.reference.block(0, 40) for term in logits]
        parts = [prove_v2.name(term) if type(term) is not int else term
                 for first in range(0, 40, 8) for logits, _ in tracer.reference.block(first, first + 8) for term in logits]
        self.assertEqual(whole, parts)

    def test_the_command(self):
        _, _, loads = self.recorded("pu3_flat", "state")
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            image = {"target": self.target, "contract_sha256": self.entry["contract_sha256"], "variant": "state", "hop": 64,
                     "epoch_at": None, "classes": ["a", "b", "c"]}
            (folder / "image.json").write_text(json.dumps(image))
            args = SimpleNamespace(action="prove", target=self.target, allow_staged_target=True, image_dir=folder, hops=2,
                                   model=MODELS / "pu3_flat/model.onnx", counterexample=folder / "bad.hex")
            for change, code in ((0, 0), (1 << 6, 1)):
                (folder / "load.hex").write_text("".join(f"{addr:08x} {word ^ change * (addr == 0x10002000):08x}\n" for addr, word in loads))
                result, rc = fv.run_v2(args)
                self.assertEqual((rc, result["result"]), (code, ("PROVEN", "DIFFERS")[code]), result)
                self.assertEqual((folder / "bad.hex").exists(), bool(code))
            self.assertEqual(len((folder / "bad.hex").read_text().split()), 32)


if __name__ == "__main__":
    unittest.main()
