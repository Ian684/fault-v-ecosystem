"""Run the pinned FaultCC build recipes and expose verified build artifacts."""
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
from threading import Event, Lock, Thread
from tempfile import TemporaryDirectory
from time import monotonic
from uuid import uuid4

from refresh_demo import ROOT, read
from workspace import WORKSPACE_SOURCE

MODELS = {"speech": "speech_flat_head.onnx", "paderborn": "paderborn_flat_head.onnx"}
NETWORKS = {"speech-network": "kws10_primary_flat", "paderborn-network": "pu3_gap"}
# Backends whose packages passed FaultSim and two RTL boots (k8-scenario-b-audit-20261210T035958Z-8e1892f5).
NETWORK_BACKENDS = {"kws10_primary_flat": "packed", "pu3_gap": "scalar"}
NETWORK_RUN = "k8-scenario-b-onnx-20261207T123622Z-da4c8ddb"
NETWORK_SHA256 = "f269965c85b157af43eb4ebad49b107d0614c4ef3b4c6e51cc27fd5a5e4e6a72"
NATIVE_INPUTS = "k3-cc-native-20261204T094530Z-81baa670"
SOURCE_JOB = "scenario-a"
OS_JOB = "scenario-c"
WORKSPACE_JOB = "workspace-source"
MODEL_FIT_RUN = "k4-os-model-fit-20261204T100125Z-30784f6b"
MODEL_FIT_SHA256 = "9bf868d05c72588bfafd777353d7dd86a3fcc96ad6879a49398e73158ae5c8ea"
OS_STEPS = 2_000_000
SOURCE_SHA256 = "d55c46bec07c1996d29296580db58fec11fda36cca6fa3a96e8faaa902e2ff96"
MODEL_RUN = "k3-cc-import-20261203T133248Z-5120b8e2"
TARGET = "fv1-asic-core"
ARTIFACTS = {"lowered.c", "app/firmware.elf", "app/firmware.map", "app/firmware.fvp"}
# 2.0 target (ACTIVE since ADR 0025); its lock status is read from the lock and shown with every 2.0 result.
V2_TARGET = "fv2-pynq-k4_75"
V2_SOURCE_JOB, V2_NETWORK_JOB = "v2-source", "v2-network"
V2_SOURCE = "examples/v2-zmmul/main.c"
# SDK user C that passed FaultSim and two 2.0 RTL boots; its oracle hash binds the Studio run's outputs.
V2_SDK_RUN, V2_SDK_SHA256 = "k7-v2-sdk-20261210T100039Z-d0888f1b", "90ba72336fdf2f4efec75695eeee0f06c17ed8c4ced382ceb732d09ab5267948"
V2_SDK_INPUTS = [16, 0, 1, 0xFFFFFFFF, 0x80000000, 0x7FFFFFFF, 0x00010001, 0xFF7F8001, 0x12345678,
                 0xDEADBEEF, 0x01020304, 0x80808080, 0x7F7F7F7F, 0x0000FFFF, 0xFFFF0000, 0x55AA55AA, 0xC0FFEE00]
# Model cases that matched the contract reference on every hop of two 2.0 RTL boots.
V2_NN_RUN, V2_NN_SHA256 = "k7-v2-nn-20261210T144949Z-8bcd8c50", "bcd80d2acbcfa416a8d17ab928f46c126b13f9a41b81feca66ed57ee4af5f635"
V2_NETWORK = ("pu3_gap", 64)
V2_BOARD_RUN, V2_BOARD_SHA256 = ("k7-v2-board-20261210T115444Z-447ef5c5",
                                 "7a904dbe56e57b828c6d4177b6ecc2646e353df2a3506de5b0b0fbdb88bbee14")


def checked(path, digest):
    raw = path.read_bytes()
    if sha256(raw).hexdigest() != digest:
        raise ValueError("artifact digest mismatch")
    return raw


def stop_compiler(process):
    if process.poll() is not None:
        return
    if os.name == "nt":
        taskkill = Path(os.environ["SystemRoot"]) / "System32/taskkill.exe"
        result = subprocess.run([str(taskkill), "/PID", str(process.pid), "/T", "/F"],
                                capture_output=True, timeout=5, creationflags=subprocess.CREATE_NO_WINDOW)
        if result.returncode != 0 and process.poll() is None:
            raise OSError("compiler process tree did not stop")
    else:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            return


def run_compiler(command, timeout, cancelled):
    if cancelled.is_set():
        return "cancelled", None, b""
    options = {} if os.name == "nt" else {"start_new_session": True}
    with subprocess.Popen(command, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.PIPE, **options) as proc:
        deadline = monotonic() + timeout
        while not cancelled.is_set() and monotonic() < deadline:
            try:
                stdout, _ = proc.communicate(timeout=max(0.001, min(0.1, deadline - monotonic())))
            except subprocess.TimeoutExpired:
                continue
            return None, proc.returncode, stdout
        stop_compiler(proc)
        proc.communicate(timeout=5)
        return ("cancelled" if cancelled.is_set() else "timed_out"), proc.returncode, b""


class BuildJobs:
    def __init__(self, python, timeout):
        self.python = python
        self.timeout = timeout
        self.lock = Lock()
        self.jobs = {}
        self.running = None
        self.cancellation = None

    def start(self, model, source=None):
        if model not in MODELS and model not in NETWORKS and model not in (SOURCE_JOB, OS_JOB, WORKSPACE_JOB,
                                                                            V2_SOURCE_JOB, V2_NETWORK_JOB):
            raise ValueError("unknown model")
        if (model == WORKSPACE_JOB) != (source is not None):
            raise ValueError("a workspace source must be given only for workspace builds")
        with self.lock:
            if self.running is not None:
                return None
            if len(self.jobs) >= 16:
                del self.jobs[next(iter(self.jobs))]
            job = uuid4().hex
            self.running = job
            cancelled = Event()
            self.cancellation = cancelled
            record = {"id": job, "model": model, "status": "running"}
            if source is not None:
                record.update(workspace=source["workspace"], source=source["name"])
            self.jobs[job] = record
        Thread(target=self.build, args=(job, model, cancelled, source), daemon=True).start()
        return record.copy()

    def get(self, job):
        with self.lock:
            return self.jobs.get(job)

    def cancel(self, job):
        with self.lock:
            if job not in self.jobs:
                return None
            if self.running != job:
                return False
            self.cancellation.set()
            return True

    def build(self, job, model, cancelled, source=None):
        result = {"id": job, "model": model, "status": "failed", "error": "FaultCC build or verification failed"}
        if source is not None:
            result.update(workspace=source["workspace"], source=source["name"])
        try:
            if model == WORKSPACE_JOB:
                self.build_workspace(job, source, cancelled, result)
                return
            if model == SOURCE_JOB:
                self.build_source(job, cancelled, result)
                return
            if model == OS_JOB:
                self.build_runtime(job, cancelled, result)
                return
            if model in NETWORKS:
                self.build_network(job, model, cancelled, result)
                return
            if model == V2_SOURCE_JOB:
                self.build_v2_source(job, cancelled, result)
                return
            if model == V2_NETWORK_JOB:
                self.build_v2_network(job, cancelled, result)
                return
            source, verified = read(MODEL_RUN)
            filename = MODELS[model]
            digest = verified["files_sha256"][filename]
            checked(source / filename, digest)
            command = [self.python, "-B", str(ROOT / "tests/run_cc_v1.py"), str(source / filename), "--sim-only"]
            stopped, exit_code, stdout = run_compiler(command, self.timeout, cancelled)
            if stopped:
                result.update(status=stopped, error="FaultCC cancelled" if stopped == "cancelled"
                              else "FaultCC exceeded the configured time limit", compiler_exit=exit_code)
                return
            if not stdout:
                raise ValueError("compiler did not produce a receipt")
            summary = json.loads(stdout)
            run = summary["run_id"]
            if not re.fullmatch(r"k3-cc-v1-\d{8}T\d{6}Z-[0-9a-f]{8}", run):
                raise ValueError("invalid compiler receipt")
            result["receipt"] = run
            output = ROOT / "evidence" / run
            receipt_raw = (output / "receipt.json").read_bytes()
            receipt = json.loads(receipt_raw)
            if (exit_code or receipt["exit"] or receipt["run_id"] != run
                    or receipt["model_sha256"] != digest or receipt["verification_scope"] != "FaultSim"):
                raise ValueError("build or functional verification failed")
            artifacts = {name: receipt["files_sha256"][name] for name in sorted(ARTIFACTS)}
            for name, checksum in artifacts.items():
                checked(output / name, checksum)
            artifacts["receipt.json"] = sha256(receipt_raw).hexdigest()
            ir = json.loads(checked(output / "lower.stdout", receipt["files_sha256"]["lower.stdout"]))
            result.update(status="passed", verification_scope=receipt["verification_scope"],
                          target=ir["target"], operators=[node["op"] for node in ir["nodes"]],
                          graph=[{key: node[key] for key in ("op", "inputs", "output")} for node in ir["nodes"]],
                          workspace=receipt["lowering"]["workspace"], sections=receipt["elf_sections"],
                          package_sha256=receipt["package_sha256"], retired=receipt["sim_retires"],
                          comparisons=receipt["compare_scalar_outputs_per_boot"], artifacts=artifacts)
            result.pop("error")
        except (OSError, ValueError, KeyError, subprocess.SubprocessError):
            result.update(status="failed", error="FaultCC build or verification failed")
        finally:
            with self.lock:
                if cancelled.is_set() and result["status"] == "passed":
                    result = {"id": job, "model": model, "status": "cancelled", "error": "FaultCC cancelled"}
                self.jobs[job] = result
                self.running = None
                self.cancellation = None

    def build_source(self, job, cancelled, result):
        source = ROOT / "examples/scenario-a/main.c"
        checked(source, SOURCE_SHA256)
        run = "studio-source-" + job
        work = ROOT / ".tooling" / run
        command = [self.python, "-B", str(ROOT / "fv.py"), "firmware", "build", "--source", str(source),
                   "--target", TARGET, "--output-dir", str(work)]
        stopped, exit_code, stdout = run_compiler(command, self.timeout, cancelled)
        if stopped:
            result.update(status=stopped, compiler_exit=exit_code)
            return
        if exit_code:
            raise ValueError("SDK source compilation failed")
        manifest = json.loads(stdout)
        if manifest["source_sha256"] != SOURCE_SHA256:
            raise ValueError("compiled C source identity differs")
        files = ("application.c", "firmware.elf", "firmware.map", "firmware.fvp")
        artifacts = {name: manifest["files_sha256"][name] for name in files}
        if artifacts["firmware.fvp"] != manifest["package_sha256"]:
            raise ValueError("built package identity differs")
        output = ROOT / "evidence" / run
        output.mkdir()
        for filename, digest in artifacts.items():
            (output / filename).write_bytes(checked(work / filename, digest))
        (output / "build.json").write_bytes(stdout)
        artifacts["build.json"] = sha256(stdout).hexdigest()
        result.update(status="passed", verification_scope="SDK_SOURCE", receipt=run, target=manifest["target"],
                      source_sha256=manifest["source_sha256"], package_sha256=manifest["package_sha256"],
                      artifacts=artifacts)
        result.pop("error")

    def build_workspace(self, job, source, cancelled, result):
        """Build a snapshot of one C file read from an allowlisted workspace."""
        digest = sha256(source["bytes"]).hexdigest()
        if digest != source["sha256"] or not WORKSPACE_SOURCE.fullmatch(source["name"]):
            raise ValueError("workspace source snapshot differs")
        run = "studio-workspace-" + job
        work = ROOT / ".tooling" / run
        (work / "input").mkdir(parents=True)
        snapshot = work / "input" / source["name"]
        snapshot.write_bytes(source["bytes"])
        command = [self.python, "-B", str(ROOT / "fv.py"), "firmware", "build", "--source", str(snapshot),
                   "--target", TARGET, "--output-dir", str(work / "out")]
        stopped, exit_code, stdout = run_compiler(command, self.timeout, cancelled)
        if stopped:
            result.update(status=stopped, compiler_exit=exit_code,
                          error="SDK build cancelled" if stopped == "cancelled" else "SDK build exceeded the configured time limit")
            return
        if exit_code:
            result.update(error="The SDK rejected this C source", compiler_exit=exit_code)
            return
        manifest = json.loads(stdout)
        if manifest["source_sha256"] != digest:
            raise ValueError("compiled C source identity differs")
        files = ("application.c", "firmware.elf", "firmware.map", "firmware.fvp")
        artifacts = {name: manifest["files_sha256"][name] for name in files}
        if artifacts["firmware.fvp"] != manifest["package_sha256"]:
            raise ValueError("built package identity differs")
        output = ROOT / "evidence" / run
        output.mkdir()
        for filename, file_digest in artifacts.items():
            (output / filename).write_bytes(checked(work / "out" / filename, file_digest))
        (output / "build.json").write_bytes(stdout)
        artifacts["build.json"] = sha256(stdout).hexdigest()
        result.update(status="passed", verification_scope="SDK_WORKSPACE_SOURCE", receipt=run, target=manifest["target"],
                      source_sha256=digest, package_sha256=manifest["package_sha256"], artifacts=artifacts)
        result.pop("error")

    def build_runtime(self, job, cancelled, result):
        receipt = ROOT / "evidence" / MODEL_FIT_RUN / "receipt.json"
        checked(receipt, MODEL_FIT_SHA256)
        run = "studio-os-" + job
        work = ROOT / ".tooling" / run
        command = [self.python, "-B", str(ROOT / "fv.py"), "os", "build", "--target", TARGET,
                   "--models", str(receipt), "--output-dir", str(work)]
        stopped, exit_code, stdout = run_compiler(command, self.timeout, cancelled)
        if stopped:
            result.update(status=stopped, compiler_exit=exit_code,
                          error="FaultOS build cancelled" if stopped == "cancelled" else "FaultOS build exceeded the configured time limit")
            return
        if exit_code:
            raise ValueError("FaultOS application build failed")
        manifest = json.loads(stdout)
        artifacts = {name: manifest["files_sha256"][name] for name in ("models.h", "firmware.elf", "firmware.map", "firmware.fvp")}
        if artifacts["firmware.fvp"] != manifest["package_sha256"]:
            raise ValueError("built package identity differs")
        for filename, digest in artifacts.items():
            checked(work / filename, digest)
        simulate = [self.python, "-B", str(ROOT / "fv.py"), "sim", "run", str(work / "firmware.fvp"),
                    "--target", TARGET, "--max-steps", str(OS_STEPS)]
        stopped, sim_exit, sim_stdout = run_compiler(simulate, self.timeout, cancelled)
        if stopped:
            result.update(status=stopped, simulator_exit=sim_exit,
                          error="FaultSim cancelled" if stopped == "cancelled" else "FaultSim exceeded the configured time limit")
            return
        observed = json.loads(sim_stdout)
        if (sim_exit or observed["halt"][0] != 9 or observed["output"] != manifest["completion"]
                or observed["package_sha256"] != manifest["package_sha256"]):
            raise ValueError("FaultOS application did not complete in FaultSim")
        output = ROOT / "evidence" / run
        output.mkdir()
        for filename, digest in artifacts.items():
            (output / filename).write_bytes(checked(work / filename, digest))
        (output / "build.json").write_bytes(stdout)
        (output / "faultsim.json").write_bytes(sim_stdout)
        artifacts["build.json"] = sha256(stdout).hexdigest()
        artifacts["faultsim.json"] = sha256(sim_stdout).hexdigest()
        jobs = observed["accelerator_transactions"]
        result.update(status="passed", verification_scope="FAULTOS_SIM", receipt=run, target=manifest["target"],
                      policy=manifest["policy"], mix=manifest["mix"], models_sha256=manifest["models_sha256"],
                      inputs_per_model=manifest["inputs_per_model"], package_sha256=manifest["package_sha256"],
                      retired=observed["retirements"], accelerator_events=len(jobs),
                      uart=chr(observed["output"]["uart_data"]), artifacts=artifacts)
        result.pop("error")

    def build_network(self, job, model, cancelled, result):
        name = NETWORKS[model]
        folder = ROOT / "evidence" / NETWORK_RUN
        pinned = json.loads(checked(folder / "receipt.json", NETWORK_SHA256))["models"][name]
        graph = folder / name / "model.onnx"
        sample = ROOT / ".tooling" / NATIVE_INPUTS / f"{name}.int8"
        checked(graph, pinned["onnx_sha256"])
        checked(sample, pinned["input_sha256"])
        run = "studio-native-" + job
        work = ROOT / ".tooling" / run
        command = [self.python, "-B", str(ROOT / "fv.py"), "cc", "compile", str(graph), "--target", TARGET,
                   "--mode", "full", "--input", str(sample), "--out", str(work)]
        if NETWORK_BACKENDS[name] == "packed":
            command.extend(("--backend", "packed"))
        stopped, exit_code, stdout = run_compiler(command, self.timeout, cancelled)
        if stopped:
            result.update(status=stopped, compiler_exit=exit_code,
                          error="FaultCC cancelled" if stopped == "cancelled" else "FaultCC exceeded the configured time limit")
            return
        if exit_code:
            raise ValueError("full-network compilation failed")
        manifest = json.loads(stdout)
        manifest_raw = (work / "deployment.json").read_bytes()
        if (json.loads(manifest_raw) != manifest or manifest["ir"]["source_sha256"] != pinned["onnx_sha256"]
                or manifest["gpio"]["input_sha256"] != pinned["input_sha256"]):
            raise ValueError("full-network deployment identity differs")
        artifacts = {name: manifest["files_sha256"][name] for name in
                     ("model.c", "firmware.elf", "firmware.map", "firmware.fvp", "uart.bin")}
        for filename, digest in artifacts.items():
            checked(work / filename, digest)
        artifacts["deployment.json"] = sha256(manifest_raw).hexdigest()
        output = ROOT / "evidence" / run
        output.mkdir()
        for filename, digest in artifacts.items():
            (output / filename).write_bytes(checked(work / filename, digest))
        result.update(status="passed", verification_scope="SDK_BUILD", receipt=run,
                      target=manifest["target"], workspace=manifest["memory"]["scratch"],
                      sections={item["name"]: item["size"] for item in manifest["segments"]},
                      package_sha256=artifacts["firmware.fvp"], artifacts=artifacts)
        result.pop("error")

    def staged(self, *args):
        return [self.python, "-B", str(ROOT / "fv.py"), "v2", *args, "--target", V2_TARGET]

    def v2_status(self):
        lock = json.loads((ROOT / "contracts/target.lock.json").read_bytes())
        return next(item for item in lock["v2_targets"] if item["id"] == V2_TARGET)["status"]

    def build_v2_source(self, job, cancelled, result):
        sdk = json.loads(checked(ROOT / "evidence" / V2_SDK_RUN / "receipt.json", V2_SDK_SHA256))
        source = ROOT / V2_SOURCE
        run = "studio-v2-source-" + job
        work = ROOT / ".tooling" / run
        stopped, exit_code, stdout = run_compiler(self.staged("build", str(source), "--output-dir", str(work)),
                                                  self.timeout, cancelled)
        if stopped:
            result.update(status=stopped, compiler_exit=exit_code)
            return
        if exit_code:
            raise ValueError("2.0 SDK build failed")
        image = json.loads(stdout)
        if (image["target"], image["contract_sha256"]) != (V2_TARGET, sdk["contract_sha256"]):
            raise ValueError("2.0 image identity differs from the locked target")
        (work / "input.hex").write_text("".join(f"{w:08x}\n" for w in V2_SDK_INPUTS), encoding="ascii")
        stopped, sim_exit, sim_stdout = run_compiler(
            self.staged("sim", str(work), "--input", str(work / "input.hex")), self.timeout, cancelled)
        if stopped:
            result.update(status=stopped, simulator_exit=sim_exit)
            return
        observed = json.loads(sim_stdout)
        words = b"".join(int(w, 16).to_bytes(4, "little") for w in observed["output"])
        if sim_exit or observed["halt"][0] != 9 or sha256(words).hexdigest() != sdk["oracle_sha256"]:
            raise ValueError("2.0 FaultSim output differs from the RTL-verified oracle")
        output = ROOT / "evidence" / run
        output.mkdir()
        artifacts = {}
        for name in ("main.c", "firmware.elf", "firmware.map", "load.hex", "image.json"):
            data = (work / name).read_bytes()
            (output / name).write_bytes(data)
            artifacts[name] = sha256(data).hexdigest()
        (output / "faultsim.json").write_bytes(sim_stdout)
        artifacts["faultsim.json"] = sha256(sim_stdout).hexdigest()
        result.update(status="passed", verification_scope="V2_SDK_FAULTSIM", receipt=run, target=V2_TARGET,
                      target_status=self.v2_status(), march=image["march"],
                      zmmul_instructions=image["zmmul_instructions"], imem_words=image["imem_words"],
                      dmem_words=image["dmem_words"], outputs=len(observed["output"]), retired=observed["retired"],
                      oracle_sha256=sdk["oracle_sha256"], rtl_receipt=V2_SDK_RUN, artifacts=artifacts)
        result.pop("error")

    def build_v2_network(self, job, cancelled, result):
        name, hop = V2_NETWORK
        nn = json.loads(checked(ROOT / "evidence" / V2_NN_RUN / "receipt.json", V2_NN_SHA256))["models"][name]
        folder = ROOT / "evidence" / NETWORK_RUN
        graph = folder / name / "model.onnx"
        checked(graph, nn["onnx_sha256"])
        run = "studio-v2-network-" + job
        work = ROOT / ".tooling" / run
        stopped, exit_code, stdout = run_compiler(
            self.staged("compile", str(graph), "--hop", str(hop), "--variant", "state", "--hops", str(nn["hops"]),
                        "--output-dir", str(work)),
            self.timeout, cancelled)
        if stopped:
            result.update(status=stopped, compiler_exit=exit_code)
            return
        if exit_code:
            raise ValueError("2.0 model compilation failed")
        image = json.loads(stdout)
        lowered = sha256((work / "model.json").read_bytes()).hexdigest()
        if (image["target"] != V2_TARGET or image["model_source_sha256"] != nn["ir_source_sha256"]
                or lowered != nn["lowered_sha256"] or image["imem_words"] != nn["imem_words"]
                # REL02 delta D10: the load list must be the one the RTL run simulated, not just the CLI's.
                or sha256((work / "load.hex").read_bytes()).hexdigest() != nn["load_sha256"]):
            raise ValueError("2.0 compile differs from the RTL-verified case")
        board = self.v2_board_bundle(name, work, cancelled)
        output = ROOT / "evidence" / run
        output.mkdir()
        artifacts = {}
        for item in ("model.json", "fv2_model.h", "load.hex", "image.json"):
            data = (work / item).read_bytes()
            (output / item).write_bytes(data)
            artifacts[item] = sha256(data).hexdigest()
        result.update(status="passed", verification_scope="V2_COMPILE", receipt=run, target=V2_TARGET, network=name,
                      target_status=self.v2_status(),
                      hop=hop, variant=image["variant"], classes=image["classes"], imem_words=image["imem_words"],
                      output_record=image["output_record"], lowered_sha256=lowered, rtl_receipt=V2_NN_RUN,
                      rtl_hops_matching=[b["hops_matching_reference"] for b in nn["boots"]], rtl_hops=nn["hops"],
                      board=board, artifacts=artifacts)
        result.pop("error")

    def v2_board_bundle(self, name, image, cancelled):
        """Board prepare/ingest for the compiled image, offline: the bundle made from this compile must hash as the
        bundle the board ran, and the board's archived JSONL must pass ingest against the RTL bench's words."""
        # The input stream is recomputed by the board runner's own definition, in the compiler environment (onnx).
        code = ("import sys; sys.path.insert(0, 'tests'); import run_v2_board; "
                "print(' '.join(f'{w:08x}' for w in run_v2_board.nn_reference(sys.argv[1])[1]))")
        stopped, exit_code, out = run_compiler([self.python, "-B", "-c", code, name], self.timeout, cancelled)
        if stopped or exit_code:
            raise ValueError("2.0 input stream could not be recomputed")
        stream = [int(word, 16) for word in out.split()]
        archived = json.loads(checked(ROOT / "evidence" / V2_BOARD_RUN / "receipt.json", V2_BOARD_SHA256))
        rtl = ROOT / "evidence" / V2_NN_RUN / name / "verilator-run.stdout"
        expected = [line.split()[4] for line in rtl.read_text(encoding="ascii").splitlines() if line.startswith("V2_OUT 0 ")]
        with TemporaryDirectory(dir=ROOT / ".tooling") as temp:
            temp = Path(temp)
            (temp / "stream.hex").write_text("".join(f"{w:08x}\n" for w in stream), encoding="ascii")
            (temp / "expected.hex").write_text("\n".join(expected) + "\n", encoding="ascii")
            stopped, code, out = run_compiler(self.staged(
                "board-prepare", str(image), "--input", str(temp / "stream.hex"), "--mode", "stream",
                "--results", str(len(expected)), "--output-dir", str(temp / "bundle")), self.timeout, cancelled)
            if stopped or code:
                raise ValueError("2.0 board bundle preparation failed")
            bundle = json.loads(out)["files_sha256"]
            stopped, code, out = run_compiler(self.staged(
                "board-ingest", str(temp / "bundle"), str(ROOT / "evidence" / V2_BOARD_RUN / f"{name}.jsonl"),
                "--expected", str(temp / "expected.hex")), self.timeout, cancelled)
            if stopped:
                raise ValueError("2.0 board ingest stopped")
            ingest = json.loads(out)
        return {"run": V2_BOARD_RUN, "evidence_level": "BOARD_MEASURED", "bundle_sha256": bundle,
                "bundle_matches_board_run": bundle == archived["cases"][name]["bundle_sha256"],
                "ingest_verdict": ingest["verdict"], "ingest_exit": code,
                "boots": [{k: b[k] for k in ("boot", "words", "matches_expected", "counters_agree")} for b in ingest["boots"]]}

    def debug(self, result):
        folder = ROOT / "evidence" / result["receipt"]
        package = folder / "app/firmware.fvp"
        checked(package, result["artifacts"]["app/firmware.fvp"])
        receipt = json.loads(checked(folder / "receipt.json", result["artifacts"]["receipt.json"]))
        symbols = folder / "app/firmware-symbols.stdout"
        listing = folder / "app/disassembly.stdout"
        for artifact in (symbols, listing):
            checked(artifact, receipt["files_sha256"][artifact.relative_to(folder).as_posix()])
        commands = [{"op": "break", "address": "main"}, {"op": "run", "limit": 1024},
                    {"op": "registers"}, {"op": "disassemble", "address": "main", "count": 4},
                    {"op": "memory", "address": "0x10000000", "size": 16}, {"op": "step"},
                    {"op": "history"}]
        # Repeated reads use the same recipe and avoid mutating the build evidence.
        work = ROOT / ".tooling"
        work.mkdir(exist_ok=True)
        with TemporaryDirectory(prefix="studio-debug-", dir=work) as temp:
            script = Path(temp) / "commands.json"
            script.write_text(json.dumps(commands), encoding="ascii")
            result = subprocess.run(
                [sys.executable, "-B", str(ROOT / "fv.py"), "debug", "script", str(package), str(script),
                 "--target", TARGET, "--symbols", str(symbols), "--listing", str(listing)],
                cwd=ROOT, capture_output=True, timeout=12, check=True,
            )
        return json.loads(result.stdout)
