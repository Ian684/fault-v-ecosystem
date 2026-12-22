"""The DOT4-engine backend of the v1 compiler: plans, refusals and the command that runs a compiled network.

tests/test_nn_v1.py checks the kernels, tests/fuzz_compiler.py random networks, tests/run_v1_timed.py the RTL."""
from copy import deepcopy
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest

from fv import ROOT, load_profile, sha
from o01_rtl import RUNS, archive
from test_cli_malformed import V1, call

sys.path[:0] = [str(ROOT / "packages" / name) for name in ("fault-cc", "fault-sdk", "fault-sim", "fault-nn")]
import native  # noqa: E402
from firmware import inspect  # noqa: E402
from soc import LabInput, boot_words  # noqa: E402
from v1_timed import TimedBus, run  # noqa: E402

ARCHIVE = ROOT / "evidence/k3-cc-native-20261204T124202Z-0487f51e"
RTL = ROOT / "evidence/v1-timed-rtl-20261222T222454Z-73c72555"         # the four packages, and what the RTL did with them
ONNX = ROOT / "evidence/k8-scenario-b-onnx-20261207T123622Z-da4c8ddb"
PROFILE, LOCK = load_profile("fv1-asic-core")
# (taps, stride, input channels, filters) of the convolutions, worked out by hand:
# pu3    (8, 4, 1, 8)   (4, 4, 8, 16)  (4, 2, 16, 16), 1,024 samples: 256, 64 and 32 frames
# kws10  (32, 8, 1, 16) (8, 4, 16, 24) (8, 8, 24, 16), 8,192 samples: 1,024, 256 and 32 frames
JOBS = {"pu3": {"conv0": (8, 8 * 256), "conv1": (32, 16 * 64), "conv2": (64, 16 * 32)},
        "kws10": {"conv0": (32, 16 * 1024), "conv1": (128, 24 * 256), "conv2": (192, 16 * 32)}}
RINGS = {"pu3": [2 * 8, 4 * 8, 2 * 4 * 16, 32 * 16], "kws10": [2 * 32, 2 * 8 * 16, 8 * 24, 32 * 16]}


def network(name):
    return json.loads((ARCHIVE / name / "lower.stdout").read_bytes())


class EnginePlanTests(unittest.TestCase):
    def test_every_filter_of_the_frozen_networks_is_one_job(self):
        for name in ("pu3_flat", "pu3_gap", "kws10_primary_flat", "kws10_gap"):
            with self.subTest(model=name):
                family = name.split("_")[0]
                _, plan, payload = native.lower_external(network(name), 4096, engine=True)
                expected = dict(JOBS[family])
                if name.endswith("flat"):
                    expected["fc1"] = (32 * 16, 16)
                self.assertEqual(plan["engine"], {layer: {"lanes": lanes, "filters_summed": jobs, "engine_jobs": jobs}
                                                  for layer, (lanes, jobs) in expected.items()})
                self.assertEqual(plan["ring_sizes"], RINGS[family])
                self.assertEqual(plan["workspace_bytes"], sum(RINGS[family]))
                self.assertTrue(native.check_target_memory(plan, 4096, 16384)["minimum_fits"])
                # The parameters travel in the same order as for the other backends.
                self.assertEqual(payload, native.lower_external(network(name), 4096)[2])

    def test_shapes_the_engine_cannot_take_run_on_the_cpu(self):
        ir = network("pu3_flat")
        ir["convs"][0].update(stride=2)                         # 512 frames, every second window starts on a word
        for row in ir["convs"][1]["weights"]:
            del row[-2:]                                        # 30 products: not whole words
        use = native.engine_use(ir)
        self.assertEqual(use["conv0"], {"lanes": 8, "filters_summed": 8 * 512, "engine_jobs": 8 * 256})
        self.assertEqual(use["conv1"], {"lanes": 30, "filters_summed": 16 * 128, "engine_jobs": 0})

    def test_blocks_start_on_a_word(self):
        ir = network("pu3_flat")
        for name in ("weights", "bias"):
            ir["fc1"][name] = ir["fc1"][name][:3]
        ir["fc2"]["weights"] = [row[:3] for row in ir["fc2"]["weights"]]
        _, plan, _ = native.lower_external(ir, sum(RINGS["pu3"]) + 12, engine=True)
        self.assertEqual((plan["scratch_weight"], plan["scratch_weight_bytes"]), ("fc2_weight", 12))      # 9 bytes
        ir["convs"][0]["taps"] = 5                              # 2 * 5 samples
        self.assertEqual(native.lower(ir, engine=True)[1]["ring_sizes"][0], 12)

    def test_refusals(self):
        with self.assertRaisesRegex(ValueError, "streaming head"):
            native.lower(network("pu3_flat"), stream_head=True, engine=True)
        ir = network("pu3_gap")
        for frames, fits in ((258, True), (259, False)):        # 127 * 258 = 32,766
            ir.update(frames=frames, input_window=32 * frames)
            if fits:
                native.lower(ir, engine=True)
                continue
            with self.assertRaisesRegex(ValueError, "INT16"):
                native.lower(ir, engine=True)
            native.lower(ir)
        with self.assertRaisesRegex(ValueError, "exceeds scratch"):
            native.lower_external(network("pu3_flat"), 687, engine=True)
        self.assertEqual(native.lower_external(network("pu3_flat"), 688, engine=True)[1]["scratch_weight_bytes"], 0)


class ArchivedPackageTests(unittest.TestCase):
    """The packages that ran on RTL, in FaultSim with other lab equipment."""

    def finish(self, lab):
        """(program status, UART bytes) of the pu3_gap package, whose lab input is the shortest."""
        rom = inspect((RTL / "pu3_gap/firmware.fvp").read_bytes(), PROFILE, LOCK)[1]
        bus = TimedBus(PROFILE, trace_jobs=False)
        bus.gpio_input = lab
        _, halt = run(boot_words(rom, PROFILE), bus, max_steps=1 << 20)
        self.assertEqual(halt[0], 9)
        return bus.output["program_status"], bytes(bus.uart).hex()

    def test_the_run_command_repeats_the_rtl(self):
        expected = json.loads((RTL / "receipt.json").read_bytes())["networks"]
        for name in ("pu3_gap", "pu3_flat"):
            with self.subTest(model=name):
                code, out, err = call("cc", "run", RTL / name / "firmware.fvp", *V1)
                self.assertEqual(code, 0, err)
                got, want = json.loads(out), expected[name]
                self.assertEqual({key: got[key] for key in ("backend", "package_sha256", "logits", "class", "retirements")},
                                 {"backend": "engine", "package_sha256": want["package_sha256"], "logits": want["logits"],
                                  "class": network(name)["classes"][want["class"]], "retirements": want["retired"]})
                self.assertEqual((got["timing"]["model"], got["timing"]["gpio_1_to_2_cycles"]), ("accurate", want["windows"]))
                self.assertEqual(got["network_cycles"] + got["lab_input_cycles"], want["windows"][0])
                self.assertEqual(got["timing"]["engine_busy_cycles"]["accelerator"], want["busy"])

    def test_slow_silent_and_wrong_lab_input(self):
        stream = (RTL / "pu3_gap/gpio-input.bin").read_bytes()
        parameters = json.loads((RTL / "pu3_gap/deployment.json").read_bytes())["gpio"]["parameter_bytes"]
        answer = json.loads((RTL / "receipt.json").read_bytes())["networks"]["pu3_gap"]["uart"]

        class Late(LabInput):
            """Answers each request, or only the one for bit `only`, after `looks` more looks."""
            seen, looks, only = 0, 0, None

            def read(self, gpio_out):
                if gpio_out & 8 and gpio_out & 1 != self.pins >> 1 and self.only in (None, self.bits):
                    self.seen += 1
                    if self.seen <= self.looks:
                        return self.pins
                    self.seen = 0
                return super().read(gpio_out)
        for bit in (None, 0, 1001):                 # a byte allows 2,046 looks without an answer
            for looks, expected in ((3, (1, answer)), *(((2046, (1, answer)), (2047, (2, ""))) if bit is not None else ())):
                with self.subTest(bit=bit, looks=looks):
                    lab = Late(stream)
                    lab.looks, lab.only = looks, bit
                    self.assertEqual(self.finish(lab), expected)
        self.assertEqual(self.finish(LabInput(stream[:100])), (2, ""))
        self.assertEqual(self.finish(LabInput(stream[:-1])), (3, ""))
        for position, status in ((0, 2), (parameters - 1, 2), (parameters, 3), (len(stream) - 1, 3)):
            with self.subTest(wrong_byte=position):
                changed = bytearray(stream)
                changed[position] ^= 1 << position % 8
                self.assertEqual(self.finish(LabInput(bytes(changed))), (status, ""))


class CommandTests(unittest.TestCase):
    def refused(self, *argv):
        code, out, err = call(*argv)
        self.assertEqual((code, out), (1, ""), err)
        return err

    def test_lower_options(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "model.c"
            model = ONNX / "pu3_flat/model.onnx"
            base = ("cc", "lower", model, "--format", "native-onnx", "--output", out, *V1)
            self.assertEqual(call(*base, "--engine")[0], 0)
            self.assertIn("fv_nn_v1_run", out.read_text())
            out.unlink()
            self.assertIn("streaming head", self.refused(*base, "--engine", "--stream-head"))
            head = ROOT / "evidence/k3-cc-import-20261207T131005Z-7ac3a576/speech_flat_head.onnx"
            self.assertIn("require native lowering", self.refused("cc", "lower", head, "--engine", "--output", out, *V1))
            self.assertFalse(out.exists())

    def test_the_target_must_have_the_instructions(self):
        from deploy import compile_model
        with tempfile.TemporaryDirectory() as tmp:
            sample = Path(tmp) / "window.int8"
            sample.write_bytes(bytes(1024))
            for backend, removed in (("engine", ("DOT4ACC",)), ("engine", ("ADDSAT", "MAC16")), ("packed", ("RQNT8",))):
                with self.subTest(backend=backend, removed=removed):
                    profile = deepcopy(PROFILE)
                    profile["isa"]["custom"] = [item for item in profile["isa"]["custom"] if item["name"] not in removed]
                    work = Path(tmp) / "out"
                    with self.assertRaisesRegex(ValueError, f"{backend} deployment requires {', '.join(removed)}$"):
                        compile_model(ROOT, ONNX / "pu3_flat/model.onnx", sample, work, profile, LOCK, sha, backend)
                    self.assertFalse(work.exists())

    def test_a_program_that_is_no_network(self):
        from deploy import run_model
        manifest = {"ir": {"classes": ["a", "b"]}, "uart": {"bytes": 10}, "symbols": {}, "kernel": {"backend": "engine"}}
        with tempfile.TemporaryDirectory() as tmp:
            package = Path(tmp) / "firmware.fvp"
            shutil.copy(archive(RUNS[0]) / "app/firmware.fvp", package)
            (Path(tmp) / "gpio-input.bin").write_bytes(b"")
            with self.assertRaisesRegex(ValueError, "did not finish"):
                run_model(package, manifest, PROFILE, LOCK, sha)
            self.refused("cc", "run", package, *V1)             # no deployment manifest


if __name__ == "__main__":
    unittest.main()
