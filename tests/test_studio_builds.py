"""FaultStudio's own checks of a finished build. A stand-in for the command line hands out the files and the output of an
archived build; every change to them or to the pinned inputs must end the job as failed, with the reason."""
from hashlib import sha256
import json
from pathlib import Path
import re
import shutil
import sys
from tempfile import TemporaryDirectory
from threading import Event
import unittest
from unittest import mock
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "packages/fault-studio"))
import compiler  # noqa: E402
import refresh_demo  # noqa: E402

DIGEST = "artifact digest mismatch"
HEAD_RUN = "k3-cc-v1-20261222T134547Z-d6a84ca7"
NN, BOARD, SDK, GRAPHS = (f"evidence/{run}" for run in (
    compiler.V2_NN_RUN, compiler.V2_BOARD_RUN, compiler.V2_SDK_RUN, compiler.NETWORK_RUN))


def archived(folder, *names):
    return {name: (ROOT / folder / name).read_bytes() for name in names}


def edit(raw, *path, to):
    """The JSON text with one value replaced."""
    value = json.loads(raw)
    inner = value
    for key in path[:-1]:
        inner = inner[key]
    inner[path[-1]] = to
    return json.dumps(value).encode()


class BuildTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        (self.root / "evidence").mkdir()
        (self.root / ".tooling").mkdir()
        for module in (compiler, refresh_demo):
            patch = mock.patch.object(module, "ROOT", self.root)
            patch.start()
            self.addCleanup(patch.stop)
        self.pins, self.files, self.output, self.source, self.cancelled = [], {}, {}, None, Event()

    def pin(self, *names):
        for name in names:
            target = self.root / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / name, target)
            self.pins.append(name)

    def step(self, name, command, timeout, cancelled, **options):
        """In place of run_step: the first command writes the archived files, each one returns its archived output."""
        self.commands[name] = [str(item) for item in command]
        folder = next((command[at + 1] for at, item in enumerate(command) if item in ("--output-dir", "--out")), None)
        if folder is not None and self.files:
            files, self.files_left = self.files_left, {}
            if files:
                Path(folder).mkdir(parents=True)
            for item, raw in files.items():
                (Path(folder) / item).write_bytes(raw)
        return self.output[name]

    def build(self, model):
        self.commands, self.files_left = {}, dict(self.files)
        jobs, job = compiler.BuildJobs("python", 30), uuid4().hex
        with mock.patch.object(compiler, "run_step", self.step):
            jobs.build(job, model, self.cancelled, self.source)
        return jobs.get(job)

    def passes(self, model, scope, *artifacts):
        record = self.build(model)
        self.assertEqual((record["status"], record.get("detail"), record.get("verification_scope")), ("passed", None, scope))
        self.assertEqual(set(record["artifacts"]), set(artifacts))
        folder = self.root / "evidence" / record["receipt"]
        for name, digest in record["artifacts"].items():
            self.assertEqual(sha256((folder / name).read_bytes()).hexdigest(), digest)
        return record

    def refuses(self, model, reason):
        before = set((self.root / "evidence").iterdir())
        record = self.build(model)
        self.assertEqual(record["status"], "failed")
        self.assertRegex(record["detail"], reason)
        self.assertEqual(set((self.root / "evidence").iterdir()), before)            # nothing of a refused build is kept

    def refuses_each(self, model, *outputs, pins=None, files=None, digest=DIGEST):
        """Refused: every changed pinned input, every changed built file, and each (step, path, value, reason)."""
        for name in self.pins if pins is None else pins:
            with self.subTest(pin=name):
                raw = (self.root / name).read_bytes()
                (self.root / name).write_bytes(raw + b" ")
                self.refuses(model, digest)
                (self.root / name).write_bytes(raw)
        for name in self.files if files is None else files:
            with self.subTest(file=name):
                raw = self.files[name]
                self.files[name] = raw + b" "
                self.refuses(model, digest)
                self.files[name] = raw
        for step, path, value, reason in outputs:
            with self.subTest(step=step, path=path):
                raw = self.output[step]
                self.output[step] = edit(raw, *path, to=value)
                self.refuses(model, reason)
                self.output[step] = raw

    def test_c_source(self):
        folder = "evidence/studio-source-9c736b5b460d4329bcf9215ea73ac363"
        self.pin("examples/scenario-a/main.c")
        built = ("application.c", "firmware.elf", "firmware.map", "firmware.fvp")
        self.files, self.output = archived(folder, *built), {"SDK build": archived(folder, "build.json")["build.json"]}
        self.passes(compiler.SOURCE_JOB, "SDK_SOURCE", *built, "build.json")
        self.refuses_each(compiler.SOURCE_JOB, ("SDK build", ["source_sha256"], "0", "C source identity differs"),
                          ("SDK build", ["package_sha256"], "0", "package identity differs"))
        self.cancelled.set()                                # after the last step, when no command is left to stop
        self.assertEqual(self.build(compiler.SOURCE_JOB)["status"], "cancelled")

    def test_workspace_source(self):
        folder = "evidence/studio-workspace-2aaee17f8a5c40cbb91f2a0988a270fc"
        built = ("application.c", "firmware.elf", "firmware.map", "firmware.fvp")
        self.files, self.output = archived(folder, *built), {"SDK build": archived(folder, "build.json")["build.json"]}
        raw = self.files["application.c"]
        self.source = {"workspace": "w0", "name": "mine.c", "bytes": raw, "sha256": sha256(raw).hexdigest()}
        record = self.passes(compiler.WORKSPACE_JOB, "SDK_WORKSPACE_SOURCE", *built, "build.json")
        self.assertEqual((record["workspace"], record["source"]), ("w0", "mine.c"))
        good = self.source
        for change in ({"bytes": raw + b" "}, {"name": "../mine.c"}, {"name": "mine.h"}):
            self.source = {**good, **change}
            self.refuses(compiler.WORKSPACE_JOB, "workspace source snapshot differs")

    def test_faultos(self):
        folder = "evidence/studio-os-751e34591f974d8685552ec01b228824"
        self.pin(f"evidence/{compiler.MODEL_FIT_RUN}/receipt.json")
        built = ("models.h", "firmware.elf", "firmware.map", "firmware.fvp")
        texts = archived(folder, "build.json", "faultsim.json")
        self.files, self.output = archived(folder, *built), {"FaultOS build": texts["build.json"], "FaultSim": texts["faultsim.json"]}
        record = self.passes(compiler.OS_JOB, "FAULTOS_SIM", *built, "build.json", "faultsim.json")
        self.assertEqual((record["retired"], record["uart"]), (1212879, "I"))
        unfinished = "did not complete in FaultSim"
        self.refuses_each(compiler.OS_JOB, ("FaultOS build", ["package_sha256"], "0", "package identity differs"),
                          ("FaultSim", ["halt", 0], 1, unfinished), ("FaultSim", ["output", "program_status"], 2, unfinished),
                          ("FaultSim", ["package_sha256"], "0", unfinished))

    def test_whole_network_on_the_cpu_and_on_the_engine(self):
        engine_run, digest = compiler.ENGINE_RUN
        rtl = json.loads((ROOT / "evidence" / engine_run / "receipt.json").read_bytes())["networks"]["pu3_gap"]
        cpu = json.loads((ROOT / "evidence" / compiler.CPU_AUDIT[0] / "receipt.json").read_bytes())["models"]["pu3_gap"]
        self.pin(f"{GRAPHS}/receipt.json", f"{GRAPHS}/pu3_gap/model.onnx")
        self.pin(f"evidence/{engine_run}/pu3_gap/gpio-input.bin")
        shutil.copyfile(ROOT / "evidence" / engine_run / "pu3_gap/deployment.json",
                        self.root / "evidence" / engine_run / "pu3_gap/deployment.json")       # for the size of the window
        built = ("model.c", "firmware.elf", "firmware.map", "firmware.fvp", "uart.bin")
        timed = {"package_sha256": rtl["package_sha256"], "logits": rtl["logits"], "class": "healthy", "network_cycles": 2,
                 "lab_input_cycles": 1, "cycles_by_function": {}, "timing": {"gpio_1_to_2_cycles": rtl["windows"]}}
        other = "deployment identity differs"
        for job, folder, scope, extra in (
                ("paderborn-network", "evidence/studio-native-6de9bfd816794e6bbdc0cddbd10b35dd", "SDK_BUILD", ()),
                ("paderborn-engine", f"evidence/{engine_run}/pu3_gap", "ENGINE_FAULTSIM", ("faultsim.json",))):
            with self.subTest(job=job):
                if extra:
                    self.pin(f"evidence/{engine_run}/receipt.json", f"evidence/{compiler.CPU_AUDIT[0]}/receipt.json",
                             f"evidence/{cpu['firmware_run']}/receipt.json")
                self.files = archived(folder, *built, "deployment.json")
                self.output = {"FaultCC": self.files["deployment.json"], "FaultSim": json.dumps(timed).encode()}
                record = self.passes(job, scope, *built, "deployment.json", *extra)
                self.assertEqual(self.commands["FaultCC"][-2:], ["--backend", compiler.NETWORKS[job][1]])
                self.assertEqual(record.get("cycles"), rtl["windows"][0] if extra else None)
                self.refuses_each(job, ("FaultCC", ["target"], "x", other), files=built)
                manifest = self.files["deployment.json"]
                for path in (["ir", "source_sha256"], ["gpio", "input_sha256"]):
                    self.files["deployment.json"] = self.output["FaultCC"] = edit(manifest, *path, to="0")
                    self.refuses(job, other)
        self.output["FaultCC"] = self.files["deployment.json"] = manifest
        self.refuses_each(job, ("FaultSim", ["timing", "gpio_1_to_2_cycles"], [1], "as it did on the RTL"), pins=(), files=())

    def test_operator_graph_head(self):
        source = f"evidence/{compiler.MODEL_RUN}"
        self.pin(f"{source}/receipt.json", f"{source}/paderborn_flat_head.onnx")
        shutil.copytree(ROOT / "evidence" / HEAD_RUN, self.root / "evidence" / HEAD_RUN)
        self.output = {"FaultCC": json.dumps({"run_id": HEAD_RUN}).encode()}
        record = self.passes("paderborn", "FaultSim", *compiler.ARTIFACTS, "receipt.json")
        self.assertEqual((record["operators"], set(record["graph"][0])), (["MatMulInteger", "Add", "ArgMax"], {"op", "inputs", "output"}))
        folder = f"evidence/{HEAD_RUN}"
        self.refuses_each("paderborn", *(("FaultCC", ["run_id"], run, "invalid compiler receipt") for run in ("../x", HEAD_RUN + "0")),
                          pins=[f"{source}/paderborn_flat_head.onnx", f"{folder}/lower.stdout",
                                *(f"{folder}/{name}" for name in compiler.ARTIFACTS)])
        receipt = self.root / folder / "receipt.json"
        raw = receipt.read_bytes()
        for key, value in (("exit", 1), ("run_id", "x"), ("model_sha256", "0"), ("verification_scope", "none")):
            with self.subTest(receipt=key):
                receipt.write_bytes(edit(raw, key, to=value))
                self.refuses("paderborn", "build or functional verification failed")

    def test_v2_source(self):
        folder = "evidence/studio-v2-source-ccb5ad1ac141471f90ac42d504e648f3"
        self.pin(f"{SDK}/receipt.json", "contracts/target.lock.json")
        built = ("main.c", "firmware.elf", "firmware.map", "load.hex", "image.json")
        self.files = archived(folder, *built)
        self.output = {"SDK build": self.files["image.json"], "FaultSim": archived(folder, "faultsim.json")["faultsim.json"]}
        record = self.passes(compiler.V2_SOURCE_JOB, "V2_SDK_FAULTSIM", *built, "faultsim.json")
        self.assertEqual((record["target"], record["target_status"]), (compiler.V2_TARGET, "ACTIVE"))
        lock = self.root / "contracts/target.lock.json"
        targets = json.loads(lock.read_bytes())["v2_targets"][::-1]
        targets[-1]["status"] = "RETIRED"
        lock.write_text(json.dumps({"v2_targets": targets}))
        self.assertEqual(self.build(compiler.V2_SOURCE_JOB)["target_status"], "RETIRED")
        words = json.loads(self.output["FaultSim"])["output"]
        other, wrong = "identity differs from the locked target", "differs from the RTL-verified oracle"
        self.refuses_each(compiler.V2_SOURCE_JOB, ("SDK build", ["target"], "x", other), ("SDK build", ["contract_sha256"], "x", other),
                          ("FaultSim", ["halt", 0], 1, wrong), ("FaultSim", ["output"], words[:-1], wrong),
                          pins=[f"{SDK}/receipt.json"], files=())

    def test_v2_network(self):
        folder = "evidence/studio-v2-network-59ed6fad0524427f8c580453d6a3a7cc"
        case = json.loads((ROOT / NN / "receipt.json").read_bytes())["models"]["pu3_gap"]
        board = json.loads((ROOT / BOARD / "receipt.json").read_bytes())["cases"]["pu3_gap"]
        self.pin(f"{NN}/receipt.json", f"{BOARD}/receipt.json", f"{GRAPHS}/pu3_gap/model.onnx")
        pins = list(self.pins)
        self.pin("contracts/target.lock.json", f"{NN}/pu3_gap/verilator-run.stdout")
        built = ("model.json", "fv2_model.h", "load.hex", "image.json")
        self.files = archived(folder, *built)
        boots = [{"boot": boot, "words": 200, "matches_expected": True, "counters_agree": True, "more": 1} for boot in (1, 2)]
        self.output = {
            "FaultCC": self.files["image.json"], "2.0 input stream": b"00000001 00000002",
            "2.0 proof": json.dumps({"result": "PROVEN", "load_sha256": case["load_sha256"], "hops": 35, "samples": 2240, "claim": "c"}).encode(),
            "2.0 board bundle": json.dumps({"files_sha256": board["bundle_sha256"]}).encode(),
            "2.0 board ingest": json.dumps({"verdict": "PASS", "boots": boots}).encode()}
        record = self.passes(compiler.V2_NETWORK_JOB, "V2_COMPILE", *built, "proof.json")
        self.assertEqual((record["target_status"], record["rtl_hops_matching"], record["rtl_hops"]), ("ACTIVE", [40, 40], 40))
        self.assertEqual((record["board"]["bundle_matches_board_run"], record["board"]["ingest_verdict"]), (True, "PASS"))
        self.assertEqual(record["board"]["boots"], [{key: boot[key] for key in boot if key != "more"} for boot in boots])
        # All words of the first RTL boot are what the board's log has to agree with.
        command = self.commands["2.0 board bundle"]
        self.assertEqual(command[command.index("--results") + 1], str(case["boots"][0]["words"]))
        self.output["2.0 board bundle"] = edit(self.output["2.0 board bundle"], "files_sha256", "stream.bin", to="0")
        self.assertIs(self.build(compiler.V2_NETWORK_JOB)["board"]["bundle_matches_board_run"], False)
        other = "2.0 compile differs from the RTL-verified case"
        self.refuses_each(compiler.V2_NETWORK_JOB, *(("FaultCC", [key], 1, other) for key in ("target", "model_source_sha256", "imem_words")),
                          ("2.0 proof", ["result"], "DIFFERS", "not proven"), pins=pins, files=())
        self.refuses_each(compiler.V2_NETWORK_JOB, pins=(), files=("model.json", "load.hex"), digest=other)


class QueueTests(unittest.TestCase):
    def test_one_build_at_a_time_and_a_bounded_history(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        patch = mock.patch.object(compiler, "ROOT", Path(temporary.name))        # a fresh clone: no .tooling
        patch.start()
        self.addCleanup(patch.stop)
        jobs = compiler.BuildJobs("python", 30)
        for model, source in (("unknown", None), ("speech", {"name": "x"}), (compiler.WORKSPACE_JOB, None)):
            with self.assertRaises(ValueError):
                jobs.start(model, source)
        self.assertIsNone(jobs.cancel("absent"))
        self.assertIsNone(jobs.get("absent"))
        with mock.patch.object(compiler, "Thread"):
            first = jobs.start("speech-engine")
            self.assertTrue(re.fullmatch("[0-9a-f]{32}", first["id"]))
            self.assertIsNone(jobs.start("speech"))
            self.assertTrue((compiler.ROOT / ".tooling").is_dir())
            for _ in range(16):
                jobs.running = None
                source = {"workspace": "w1", "name": "x.c"}
                record = jobs.start(compiler.WORKSPACE_JOB, source)
                self.assertEqual((record["workspace"], record["source"], record["status"]), ("w1", "x.c", "running"))
            self.assertEqual((len(jobs.jobs), jobs.get(first["id"])), (16, None))


if __name__ == "__main__":
    unittest.main()
