"""Run the pinned FaultCC build recipes and expose verified build artifacts."""
from base64 import b64decode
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
# Network and backend of each full-network job. Every package passed FaultSim and two RTL boots: those that run on the CPU
# in CPU_AUDIT, those on the DOT4 engine (ADR 0054) in ENGINE_RUN, which also has their cycles.
NETWORKS = {"speech-network": ("kws10_primary_flat", "packed"), "paderborn-network": ("pu3_gap", "scalar"),
            "speech-engine": ("kws10_primary_flat", "engine"), "paderborn-engine": ("pu3_gap", "engine")}
CPU_AUDIT = ("k8-scenario-b-audit-20261210T035958Z-8e1892f5",
             "dbf9414d65437ac45ff26cf87bcb1039c482d87344944ca89b283e78706b6f12")
ENGINE_RUN = ("v1-timed-rtl-20261222T222454Z-73c72555",
              "526c27cd36ddee1d03d7230d257daec6b63b5f47fcf2dec34b0e411e186515ff")
NETWORK_RUN = "k8-scenario-b-onnx-20261207T123622Z-da4c8ddb"
NETWORK_SHA256 = "f269965c85b157af43eb4ebad49b107d0614c4ef3b4c6e51cc27fd5a5e4e6a72"
SOURCE_JOB = "scenario-a"
OS_JOB = "scenario-c"
WORKSPACE_JOB = "workspace-source"
# The page flow.html: a network of the user from the file to the board. Its files stay in .tooling, they are no evidence.
FLOW_JOB, FLOW_BOARD_JOB = "own-network", "own-network-board"
FLOW_EXAMPLE = {"classes": "normal,outer_race,inner_race", "sample_rate": 16000}
FLOW_FILES = {"network.json", "report.json", "input.hex", "expected.hex", "image/load.hex", "image/fv2_model.h", "image/image.json"}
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
V2_SDK_RUN, V2_SDK_SHA256 = "k7-v2-sdk-20261223T095341Z-f649e074", "935cee01e0cca127ec8747ea2403e1a6cba80af48961159cab20024b9ccfac15"
V2_SDK_INPUTS = [16, 0, 1, 0xFFFFFFFF, 0x80000000, 0x7FFFFFFF, 0x00010001, 0xFF7F8001, 0x12345678,
                 0xDEADBEEF, 0x01020304, 0x80808080, 0x7F7F7F7F, 0x0000FFFF, 0xFFFF0000, 0x55AA55AA, 0xC0FFEE00]
# Model cases that matched the contract reference on every hop of two 2.0 RTL boots.
V2_NN_RUN, V2_NN_SHA256 = "k7-v2-nn-20261223T094515Z-ba8ad617", "595fb7f21e956c039f0a9ea0e7df7cf297d3198015c8a4785716d0a009e00e3a"
V2_NETWORK = ("pu3_gap", 64)
V2_BOARD_RUN, V2_BOARD_SHA256 = ("k7-v2-board-20261223T105430Z-f9d0459b",
                                 "106e617104efcf5386ad9455befe4ccb96b6ae42fe09b56d257e083c39d6a360")


def checked(path, digest):
    raw = path.read_bytes()
    if sha256(raw).hexdigest() != digest:
        raise ValueError("artifact digest mismatch")
    return raw


def engine_cycles(name):
    """RTL record of a network on the DOT4 engine, and the backend and RTL cycles of its package that runs on the CPU."""
    def receipt(run, digest):
        return json.loads(checked(ROOT / "evidence" / run / "receipt.json", digest))

    cpu = receipt(*CPU_AUDIT)["models"][name]
    cycles, = receipt(cpu["firmware_run"], cpu["firmware_receipt_sha256"])["kernel_cycles"]
    return receipt(*ENGINE_RUN)["networks"][name], "packed" if "packed" in cpu["public_compile_command"] else "scalar", cycles


def recorded_window(name):
    """The input window of a network. It ends the lab input that is archived with the RTL run."""
    folder = ROOT / "evidence" / ENGINE_RUN[0] / name
    size = json.loads((folder / "deployment.json").read_bytes())["gpio"]["sample_bytes"]
    return (folder / "gpio-input.bin").read_bytes()[-size:]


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


def flow_request(body):
    """The checked fields of a request for FLOW_JOB: the example, or a network with example windows."""
    asked = json.loads(body)
    if not isinstance(asked, dict):
        raise ValueError("not an object")
    source = {}
    if asked.get("example") is True:
        folder = ROOT / "examples/bearing-alarm"
        source.update(FLOW_EXAMPLE, name="bearing-alarm", suffix=".npz", model=(folder / "network.onnx").read_bytes(),
                      data=(folder / "windows.npz").read_bytes())
    else:
        if asked.get("suffix") not in (".npy", ".npz"):
            raise ValueError("the example windows must be a .npy or .npz file")
        source.update(name="own", suffix=asked["suffix"], classes=asked.get("classes", ""),
                      model=b64decode(asked["model"], validate=True), data=b64decode(asked["data"], validate=True))
    source["sample_rate"], source["hop"] = asked.get("sample_rate", source.get("sample_rate")), asked.get("hop")
    if (type(source["sample_rate"]) not in (int, float) or not 0 < source["sample_rate"] <= 1e9
            or source["hop"] is not None and (type(source["hop"]) is not int or not 0 < source["hop"] <= 1 << 20)
            or not isinstance(source["classes"], str) or len(source["classes"]) > 1000 or not source["classes"].isprintable()):
        raise ValueError("the sample rate, the hop or the class names cannot be used")
    return source


class Unfinished(Exception):
    """Ends a build before it passed; the fields are what the job then reports."""

    def __init__(self, **fields):
        super().__init__(fields["error"])
        self.fields = fields


def run_step(step, command, timeout, cancelled, verdict=False):
    """Standard output of one command; Unfinished if it fails, the user cancels the job or the time limit passes.

    With verdict, exit 1 with output is an answer (such as a FAIL report), not a failure."""
    code = None
    if not cancelled.is_set():
        options = {} if os.name == "nt" else {"start_new_session": True}
        with subprocess.Popen(command, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              env={**os.environ, "PYTHONIOENCODING": "utf-8"}, **options) as proc:
            deadline = monotonic() + timeout
            while not cancelled.is_set() and monotonic() < deadline:
                try:
                    stdout, stderr = proc.communicate(timeout=max(0.001, min(0.1, deadline - monotonic())))
                except subprocess.TimeoutExpired:
                    continue
                if proc.returncode == 0 or (verdict and proc.returncode == 1 and stdout):
                    return stdout
                raise Unfinished(status="failed", error=f"{step} failed", compiler_exit=proc.returncode,
                                 detail=(stderr.strip() or stdout.strip()).decode("utf-8", "replace")[-4000:])
            stop_compiler(proc)
            proc.communicate(timeout=5)
            code = proc.returncode
    stopped = cancelled.is_set()
    raise Unfinished(status="cancelled" if stopped else "timed_out", compiler_exit=code,
                     error=f"{step} cancelled" if stopped else f"{step} exceeded the configured time limit")


def keep(run, files):
    """Write the files of a finished build into evidence/<run> and return their hashes."""
    output = ROOT / "evidence" / run
    output.mkdir()
    for name, data in files.items():
        (output / name).write_bytes(data)
    return {name: sha256(data).hexdigest() for name, data in files.items()}


class BuildJobs:
    def __init__(self, python, timeout):
        self.python = python
        self.timeout = timeout
        self.lock = Lock()
        self.jobs = {}
        self.running = None
        self.cancellation = None

    def start(self, model, source=None):
        if model not in MODELS and model not in NETWORKS and model not in (SOURCE_JOB, OS_JOB, WORKSPACE_JOB, V2_SOURCE_JOB,
                                                                            V2_NETWORK_JOB, FLOW_JOB, FLOW_BOARD_JOB):
            raise ValueError("unknown model")
        if (model in (WORKSPACE_JOB, FLOW_JOB, FLOW_BOARD_JOB)) != (source is not None):
            raise ValueError("a source must be given only for the jobs that read one")
        (ROOT / ".tooling").mkdir(exist_ok=True)       # not in Git: a fresh clone has none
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
            if model == WORKSPACE_JOB:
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
        if model == WORKSPACE_JOB:
            result.update(workspace=source["workspace"], source=source["name"])

        def execute(step, command, **options):
            return run_step(step, command, self.timeout, cancelled, **options)

        try:
            if model == WORKSPACE_JOB:
                passed = self.build_workspace(job, source, execute)
            elif model == SOURCE_JOB:
                passed = self.build_c("studio-source-" + job, ROOT / "examples/scenario-a/main.c", SOURCE_SHA256,
                                      "SDK_SOURCE", execute)
            elif model == OS_JOB:
                passed = self.build_runtime(job, execute)
            elif model in NETWORKS:
                passed = self.build_network(job, model, execute)
            elif model == V2_SOURCE_JOB:
                passed = self.build_v2_source(job, execute)
            elif model == V2_NETWORK_JOB:
                passed = self.build_v2_network(job, execute)
            elif model == FLOW_JOB:
                passed = self.build_flow(job, source, execute)
            elif model == FLOW_BOARD_JOB:
                passed = self.run_flow_board(source, execute)
            else:
                passed = self.build_head(model, execute)
            result.pop("error")
            result.update(passed, status="passed")
        except Unfinished as stop:
            result.update(stop.fields)
        except (OSError, ValueError, KeyError, subprocess.SubprocessError) as exc:
            result.update(detail=f"{type(exc).__name__}: {exc}")
        finally:
            with self.lock:
                if cancelled.is_set() and result["status"] == "passed":
                    result = {"id": job, "model": model, "status": "cancelled", "error": "FaultCC cancelled"}
                self.jobs[job] = result
                self.running = None
                self.cancellation = None

    def cli(self, *args):
        return [self.python, "-B", str(ROOT / "fv.py"), *map(str, args)]

    def build_head(self, model, execute):
        source, verified = read(MODEL_RUN)
        filename = MODELS[model]
        digest = verified["files_sha256"][filename]
        checked(source / filename, digest)
        run = json.loads(execute("FaultCC", [self.python, "-B", str(ROOT / "tests/run_cc_v1.py"),
                                             str(source / filename), "--sim-only"]))["run_id"]
        if not re.fullmatch(r"k3-cc-v1-\d{8}T\d{6}Z-[0-9a-f]{8}", run):
            raise ValueError("invalid compiler receipt")
        output = ROOT / "evidence" / run
        receipt_raw = (output / "receipt.json").read_bytes()
        receipt = json.loads(receipt_raw)
        if (receipt["exit"] or receipt["run_id"] != run
                or receipt["model_sha256"] != digest or receipt["verification_scope"] != "FaultSim"):
            raise ValueError("build or functional verification failed")
        artifacts = {name: receipt["files_sha256"][name] for name in sorted(ARTIFACTS)}
        for name, checksum in artifacts.items():
            checked(output / name, checksum)
        artifacts["receipt.json"] = sha256(receipt_raw).hexdigest()
        ir = json.loads(checked(output / "lower.stdout", receipt["files_sha256"]["lower.stdout"]))
        return dict(receipt=run, verification_scope=receipt["verification_scope"],
                    target=ir["target"], operators=[node["op"] for node in ir["nodes"]],
                    graph=[{key: node[key] for key in ("op", "inputs", "output")} for node in ir["nodes"]],
                    workspace=receipt["lowering"]["workspace"], sections=receipt["elf_sections"],
                    package_sha256=receipt["package_sha256"], retired=receipt["sim_retires"],
                    comparisons=receipt["compare_scalar_outputs_per_boot"], artifacts=artifacts)

    def build_workspace(self, job, source, execute):
        """Build a snapshot of one C file read from an allowlisted workspace."""
        if sha256(source["bytes"]).hexdigest() != source["sha256"] or not WORKSPACE_SOURCE.fullmatch(source["name"]):
            raise ValueError("workspace source snapshot differs")
        run = "studio-workspace-" + job
        snapshot = ROOT / ".tooling" / run / "input" / source["name"]
        snapshot.parent.mkdir(parents=True)
        snapshot.write_bytes(source["bytes"])
        return self.build_c(run, snapshot, source["sha256"], "SDK_WORKSPACE_SOURCE", execute)

    def build_c(self, run, source, digest, scope, execute):
        """Build one C file with the v1 SDK."""
        checked(source, digest)
        work = ROOT / ".tooling" / run / "out"
        stdout = execute("SDK build", self.cli("firmware", "build", "--source", source, "--target", TARGET,
                                               "--output-dir", work))
        manifest = json.loads(stdout)
        if manifest["source_sha256"] != digest:
            raise ValueError("compiled C source identity differs")
        if manifest["files_sha256"]["firmware.fvp"] != manifest["package_sha256"]:
            raise ValueError("built package identity differs")
        files = {name: checked(work / name, manifest["files_sha256"][name])
                 for name in ("application.c", "firmware.elf", "firmware.map", "firmware.fvp")}
        return dict(verification_scope=scope, receipt=run, target=manifest["target"], source_sha256=digest,
                    package_sha256=manifest["package_sha256"], artifacts=keep(run, {**files, "build.json": stdout}))

    def build_runtime(self, job, execute):
        receipt = ROOT / "evidence" / MODEL_FIT_RUN / "receipt.json"
        checked(receipt, MODEL_FIT_SHA256)
        run = "studio-os-" + job
        work = ROOT / ".tooling" / run
        stdout = execute("FaultOS build", self.cli("os", "build", "--target", TARGET, "--models", receipt,
                                                   "--output-dir", work))
        manifest = json.loads(stdout)
        if manifest["files_sha256"]["firmware.fvp"] != manifest["package_sha256"]:
            raise ValueError("built package identity differs")
        files = {name: checked(work / name, manifest["files_sha256"][name])
                 for name in ("models.h", "firmware.elf", "firmware.map", "firmware.fvp")}
        sim_stdout = execute("FaultSim", self.cli("sim", "run", work / "firmware.fvp", "--target", TARGET,
                                                  "--max-steps", OS_STEPS))
        observed = json.loads(sim_stdout)
        if (observed["halt"][0] != 9 or observed["output"] != manifest["completion"]
                or observed["package_sha256"] != manifest["package_sha256"]):
            raise ValueError("FaultOS application did not complete in FaultSim")
        return dict(verification_scope="FAULTOS_SIM", receipt=run, target=manifest["target"],
                    policy=manifest["policy"], mix=manifest["mix"], models_sha256=manifest["models_sha256"],
                    inputs_per_model=manifest["inputs_per_model"], package_sha256=manifest["package_sha256"],
                    retired=observed["retirements"], accelerator_events=len(observed["accelerator_transactions"]),
                    uart=chr(observed["output"]["uart_data"]),
                    artifacts=keep(run, {**files, "build.json": stdout, "faultsim.json": sim_stdout}))

    def build_network(self, job, model, execute):
        name, backend = NETWORKS[model]
        folder = ROOT / "evidence" / NETWORK_RUN
        pinned = json.loads(checked(folder / "receipt.json", NETWORK_SHA256))["models"][name]
        graph = folder / name / "model.onnx"
        checked(graph, pinned["onnx_sha256"])
        run = "studio-native-" + job
        work = ROOT / ".tooling" / run
        sample = work.with_suffix(".int8")
        sample.write_bytes(recorded_window(name))
        checked(sample, pinned["input_sha256"])
        manifest = json.loads(execute("FaultCC", self.cli("cc", "compile", graph, "--target", TARGET, "--mode", "full",
                                                          "--input", sample, "--out", work, "--backend", backend)))
        manifest_raw = (work / "deployment.json").read_bytes()
        if (json.loads(manifest_raw) != manifest or manifest["ir"]["source_sha256"] != pinned["onnx_sha256"]
                or manifest["gpio"]["input_sha256"] != pinned["input_sha256"]):
            raise ValueError("full-network deployment identity differs")
        files = {item: checked(work / item, manifest["files_sha256"][item])
                 for item in ("model.c", "firmware.elf", "firmware.map", "firmware.fvp", "uart.bin")}
        verified = {"verification_scope": "SDK_BUILD"}
        if backend == "engine":
            verified, files["faultsim.json"] = self.time_engine(name, work, execute)
        artifacts = keep(run, {**files, "deployment.json": manifest_raw})
        return dict(verified, receipt=run, target=manifest["target"], workspace=manifest["memory"]["scratch"],
                    sections={item["name"]: item["size"] for item in manifest["segments"]},
                    package_sha256=artifacts["firmware.fvp"], artifacts=artifacts)

    def time_engine(self, name, work, execute):
        """Run the package on FaultSim's clock: answer and cycles must be those of the same package on the RTL."""
        rtl, cpu_backend, cpu_cycles = engine_cycles(name)
        stdout = execute("FaultSim", self.cli("cc", "run", work / "firmware.fvp", "--target", TARGET))
        seen = json.loads(stdout)
        if ((seen["package_sha256"], seen["logits"], seen["timing"]["gpio_1_to_2_cycles"])
                != (rtl["package_sha256"], rtl["logits"], rtl["windows"])):
            raise ValueError("the engine package does not run as it did on the RTL")
        cycles, = rtl["windows"]
        return dict(verification_scope="ENGINE_FAULTSIM", answer=seen["class"], logits=seen["logits"], cycles=cycles,
                    network_cycles=seen["network_cycles"], lab_input_cycles=seen["lab_input_cycles"],
                    functions=seen["cycles_by_function"], rtl_boots=rtl["boots"], rtl_receipt=ENGINE_RUN[0],
                    cpu_backend=cpu_backend, cpu_cycles=cpu_cycles), stdout

    def staged(self, *args):
        return self.cli("v2", *args, "--target", V2_TARGET)

    def v2_status(self):
        lock = json.loads((ROOT / "contracts/target.lock.json").read_bytes())
        return next(item for item in lock["v2_targets"] if item["id"] == V2_TARGET)["status"]

    def build_v2_source(self, job, execute):
        sdk = json.loads(checked(ROOT / "evidence" / V2_SDK_RUN / "receipt.json", V2_SDK_SHA256))
        run = "studio-v2-source-" + job
        work = ROOT / ".tooling" / run
        image = json.loads(execute("SDK build", self.staged("build", ROOT / V2_SOURCE, "--output-dir", work)))
        if (image["target"], image["contract_sha256"]) != (V2_TARGET, sdk["contract_sha256"]):
            raise ValueError("2.0 image identity differs from the locked target")
        (work / "input.hex").write_text("".join(f"{w:08x}\n" for w in V2_SDK_INPUTS), encoding="ascii")
        sim_stdout = execute("FaultSim", self.staged("sim", work, "--input", work / "input.hex"))
        observed = json.loads(sim_stdout)
        words = b"".join(int(w, 16).to_bytes(4, "little") for w in observed["output"])
        if observed["halt"][0] != 9 or sha256(words).hexdigest() != sdk["oracle_sha256"]:
            raise ValueError("2.0 FaultSim output differs from the RTL-verified oracle")
        files = {name: (work / name).read_bytes()
                 for name in ("main.c", "firmware.elf", "firmware.map", "load.hex", "image.json")}
        return dict(verification_scope="V2_SDK_FAULTSIM", receipt=run, target=V2_TARGET,
                    target_status=self.v2_status(), march=image["march"],
                    zmmul_instructions=image["zmmul_instructions"], imem_words=image["imem_words"],
                    dmem_words=image["dmem_words"], outputs=len(observed["output"]), retired=observed["retired"],
                    oracle_sha256=sdk["oracle_sha256"], rtl_receipt=V2_SDK_RUN,
                    artifacts=keep(run, {**files, "faultsim.json": sim_stdout}))

    def build_v2_network(self, job, execute):
        name, hop = V2_NETWORK
        nn = json.loads(checked(ROOT / "evidence" / V2_NN_RUN / "receipt.json", V2_NN_SHA256))["models"][name]
        graph = ROOT / "evidence" / NETWORK_RUN / name / "model.onnx"
        checked(graph, nn["onnx_sha256"])
        run = "studio-v2-network-" + job
        work = ROOT / ".tooling" / run
        image = json.loads(execute("FaultCC", self.staged("compile", graph, "--hop", hop, "--variant", "state",
                                                          "--hops", nn["hops"], "--output-dir", work)))
        files = {item: (work / item).read_bytes() for item in ("model.json", "fv2_model.h", "load.hex", "image.json")}
        lowered = sha256(files["model.json"]).hexdigest()
        if (image["target"] != V2_TARGET or image["model_source_sha256"] != nn["ir_source_sha256"]
                or lowered != nn["lowered_sha256"] or image["imem_words"] != nn["imem_words"]
                # REL02 delta D10: the load list must be the one the RTL run simulated, not just the CLI's.
                or sha256(files["load.hex"]).hexdigest() != nn["load_sha256"]):
            raise ValueError("2.0 compile differs from the RTL-verified case")
        proof, files["proof.json"] = self.v2_proof(work, graph, nn["load_sha256"], execute)
        board = self.v2_board_bundle(name, work, execute)
        return dict(verification_scope="V2_COMPILE", receipt=run, target=V2_TARGET, network=name,
                    target_status=self.v2_status(),
                    hop=hop, variant=image["variant"], classes=image["classes"], imem_words=image["imem_words"],
                    output_record=image["output_record"], lowered_sha256=lowered, rtl_receipt=V2_NN_RUN,
                    rtl_hops_matching=[b["hops_matching_reference"] for b in nn["boots"]], rtl_hops=nn["hops"],
                    proof=proof,
                    board=board, artifacts=keep(run, files))

    def build_flow(self, job, source, execute):
        """`fv v2 check` on the network of the user. That it does not fit or is too slow is an answer, not a failure."""
        run = "studio-flow-" + job
        work = ROOT / ".tooling" / run
        work.mkdir()
        model, data, out = work / "network.onnx", work / ("windows" + source["suffix"]), work / "out"
        model.write_bytes(source["model"])
        data.write_bytes(source["data"])
        options = [f"--classes={source['classes']}"] * bool(source["classes"]) + [f"--hop={source['hop']}"] * (source["hop"] is not None)
        try:
            execute("fv v2 check", self.staged("check", model, "--data", data, f"--sample-rate={source['sample_rate']}", *options,
                                               "--output-dir", out), verdict=True)
        except Unfinished as stop:
            lines = stop.fields.get("detail", "").splitlines()
            steps = [line.removeprefix("step: ") for line in lines if line.startswith("step: ")]
            stop.fields.update(step=steps[-1] if steps else None,
                               detail="\n".join(line for line in lines if not line.startswith("step: ")))
            raise
        report = json.loads((out / "report.json").read_bytes())
        artifacts = {name: sha256((out / name).read_bytes()).hexdigest() for name in sorted(FLOW_FILES) if (out / name).is_file()}
        return dict(verification_scope="V2_OWN_NETWORK", folder=f".tooling/{run}/out", network=source["name"], report=report,
                    artifacts=artifacts)

    def run_flow_board(self, source, execute):
        """The checked image of a finished FLOW_JOB on the board, through the open session."""
        folder = ROOT / source["folder"]
        for name, digest in source["artifacts"].items():
            checked(folder / name, digest)
        result = json.loads(execute("board run", [self.python, "-B", str(ROOT / "tests/run_flow_board.py"), str(folder)], verdict=True))
        return dict(verification_scope="V2_OWN_NETWORK_BOARD", flow=source["id"], board=result, artifacts={})

    def v2_proof(self, image, graph, load_sha256, execute):
        """ADR 0051: not only the recorded windows but every input stream gives the words of the model."""
        stdout = execute("2.0 proof", self.staged("prove", image, graph), verdict=True)
        proof = json.loads(stdout)
        if (proof["result"], proof["load_sha256"]) != ("PROVEN", load_sha256):
            raise ValueError(f"2.0 image not proven: {proof.get('reason', proof['result'])}")
        return {key: proof[key] for key in ("result", "hops", "samples", "claim")}, stdout

    def v2_board_bundle(self, name, image, execute):
        """Board prepare/ingest for the compiled image, offline: the bundle made from this compile must hash as the
        bundle the board ran, and the board's archived JSONL must pass ingest against the RTL bench's words."""
        # The input stream is recomputed by the board runner's own definition, in the compiler environment (onnx).
        code = ("import sys; sys.path.insert(0, 'tests'); import run_v2_board; "
                "print(' '.join(f'{w:08x}' for w in run_v2_board.nn_reference(sys.argv[1])[1]))")
        stream = execute("2.0 input stream", [self.python, "-B", "-c", code, name]).decode("ascii").split()
        archived = json.loads(checked(ROOT / "evidence" / V2_BOARD_RUN / "receipt.json", V2_BOARD_SHA256))
        rtl = ROOT / "evidence" / V2_NN_RUN / name / "verilator-run.stdout"
        expected = [line.split()[4] for line in rtl.read_text(encoding="ascii").splitlines() if line.startswith("V2_OUT 0 ")]
        with TemporaryDirectory(dir=ROOT / ".tooling") as temp:
            temp = Path(temp)
            (temp / "stream.hex").write_text("\n".join(stream) + "\n", encoding="ascii")
            (temp / "expected.hex").write_text("\n".join(expected) + "\n", encoding="ascii")
            bundle = json.loads(execute("2.0 board bundle", self.staged(
                "board-prepare", image, "--input", temp / "stream.hex", "--mode", "stream",
                "--results", len(expected), "--output-dir", temp / "bundle")))["files_sha256"]
            ingest = json.loads(execute("2.0 board ingest", self.staged(
                "board-ingest", temp / "bundle", ROOT / "evidence" / V2_BOARD_RUN / f"{name}.jsonl",
                "--expected", temp / "expected.hex"), verdict=True))
        return {"run": V2_BOARD_RUN, "evidence_level": "BOARD_MEASURED", "bundle_sha256": bundle,
                "bundle_matches_board_run": bundle == archived["cases"][name]["bundle_sha256"],
                "ingest_verdict": ingest["verdict"],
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
        with TemporaryDirectory(prefix="studio-debug-", dir=ROOT / ".tooling") as temp:
            script = Path(temp) / "commands.json"
            script.write_text(json.dumps(commands), encoding="ascii")
            result = subprocess.run(
                [sys.executable, "-B", str(ROOT / "fv.py"), "debug", "script", str(package), str(script),
                 "--target", TARGET, "--symbols", str(symbols), "--listing", str(listing)],
                cwd=ROOT, capture_output=True, timeout=12, check=True,
            )
        return json.loads(result.stdout)
