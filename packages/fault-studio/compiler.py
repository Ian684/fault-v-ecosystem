"""Run the pinned FaultCC build recipes and expose verified build artifacts."""
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess
import sys
from threading import Lock, Thread
from tempfile import TemporaryDirectory
from uuid import uuid4

from refresh_demo import ROOT, read

MODELS = {"speech": "speech_flat_head.onnx", "paderborn": "paderborn_flat_head.onnx"}
MODEL_RUN = "k3-cc-import-20261203T133248Z-5120b8e2"
TARGET = "fv1-asic-core"
ARTIFACTS = {"lowered.c", "app/firmware.elf", "app/firmware.map", "app/firmware.fvp"}


def checked(path, digest):
    raw = path.read_bytes()
    if sha256(raw).hexdigest() != digest:
        raise ValueError("artifact digest mismatch")
    return raw


class BuildJobs:
    def __init__(self, python, timeout):
        self.python = python
        self.timeout = timeout
        self.lock = Lock()
        self.jobs = {}
        self.running = None

    def start(self, model):
        if model not in MODELS:
            raise ValueError("unknown model")
        with self.lock:
            if self.running is not None:
                return None
            if len(self.jobs) >= 16:
                del self.jobs[next(iter(self.jobs))]
            job = uuid4().hex
            self.running = job
            record = {"id": job, "model": model, "status": "running"}
            self.jobs[job] = record
        Thread(target=self.build, args=(job, model), daemon=True).start()
        return record.copy()

    def get(self, job):
        with self.lock:
            return self.jobs.get(job)

    def build(self, job, model):
        result = {"id": job, "model": model, "status": "failed", "error": "FaultCC build or verification failed"}
        try:
            source, verified = read(MODEL_RUN)
            filename = MODELS[model]
            digest = verified["files_sha256"][filename]
            checked(source / filename, digest)
            compiled = subprocess.run(
                [self.python, "-B", str(ROOT / "tests/run_cc_v1.py"), str(source / filename), "--sim-only"],
                cwd=ROOT, capture_output=True, timeout=self.timeout, check=False,
            )
            if not compiled.stdout:
                raise ValueError("compiler did not produce a receipt")
            summary = json.loads(compiled.stdout)
            run = summary["run_id"]
            if not re.fullmatch(r"k3-cc-v1-\d{8}T\d{6}Z-[0-9a-f]{8}", run):
                raise ValueError("invalid compiler receipt")
            result["receipt"] = run
            output = ROOT / "evidence" / run
            receipt_raw = (output / "receipt.json").read_bytes()
            receipt = json.loads(receipt_raw)
            if (compiled.returncode or receipt["exit"] or receipt["run_id"] != run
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
        except subprocess.TimeoutExpired:
            result.update(status="timed_out", error="FaultCC exceeded the configured time limit")
        except (OSError, ValueError, KeyError):
            result.update(status="failed", error="FaultCC build or verification failed")
        finally:
            with self.lock:
                self.jobs[job] = result
                self.running = None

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
