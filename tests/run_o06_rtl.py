"""Run the O06 tune cases through the Scenario B GPIO deployment on pinned v1 RTL."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
import os
from pathlib import Path
from struct import pack, unpack
import sys
from types import SimpleNamespace
from uuid import uuid4

import numpy as np

from run_o06 import FREEZES, PIN, PRIOR, read_git, require
from run_rtl import ROOT, execute, load_profile, sha
from run_scenario_b_gpio import embedded_parameters, verify_stack, write_input_header
from run_sdk_smoke import module_at
from run_soc_dma import run_rtl

HOST = "o06-20261213T130034Z-9df12245"
HOST_SHA = "b367a9744c2d96b1608c399cb39b7fce9fe0b03d53ad1c4957b8d6890a28c50b"
HW = Path("E:/Codex/Fault_V2_Diamond/fault-v")
MODELS = ("pu3_flat", "kws10_primary_flat", "pu3_gap", "kws10_gap")


def archive(run, pin):
    raw = (ROOT / "evidence" / run / "receipt.json").read_bytes()
    require(sha(raw) == pin, "archive changed")
    return json.loads(raw)["models"]


def measure(work, name, profile, lock, result):
    ref = archive(PRIOR, PIN)[name]
    host = archive(HOST, HOST_SHA)[name]
    commit, manifest = FREEZES["paderborn" if name.startswith("pu3") else "speech"]
    item = json.loads(read_git(HW, commit, "models/manifests/" + manifest))["models"][name]
    raw = read_git(HW, commit, item["model"])
    oracle = read_git(HW, commit, "reference/oracle.py")
    first = ref["cases"][0]
    sample = (ROOT.parent / "fault-v-ecosystem/.tooling" / PRIOR / (name + ".int8")).read_bytes()
    require(commit == ref["commit"] and sha(raw) == ref["model_sha256"] == item["model_sha256"]
            and sha(oracle) == ref["oracle_sha256"] and sha(sample) == first["input_sha256"]
            and len(sample) == first["samples"], "freeze or tune input mismatch")
    scope = {}
    exec(compile(oracle, "pinned_oracle.py", "exec"), scope)
    value = scope["Oracle"](json.loads(raw)).window(np.frombuffer(sample, dtype=np.int8).astype(np.int64),
                                                   len(sample) - 1)
    truth = {"logits": list(map(int, value["logits"])), "class": int(value["cls"])}
    require(all(first[k] == v for k, v in truth.items()) and truth == host["cases"][0]["oracle"],
            "oracle differs from archive")
    result.update(commit=commit, model_sha256=sha(raw), oracle_sha256=sha(oracle), samples=len(sample),
                  input_sha256=sha(sample), oracle=truth)
    (work / "model.json").write_bytes(raw)
    ir = json.loads(execute([sys.executable, "-B", str(ROOT / "fv.py"), "cc", "lower", "model.json",
                             "--format", "native", "--target", profile["id"], "--stream-head",
                             "--output", "stream.c"], work, "lower"))
    source = (work / "stream.c").read_bytes()
    require(sha(source) == host["optimized"]["c_sha256"] and ir["contract_sha256"] == lock["contract_sha256"],
            "CLI source or target differs")
    compiler = module_at("native", ROOT / "packages/fault-cc/native.py")
    sizes = {r["name"]: r["size"] for r in profile["memory_map"]}
    code, plan, parameters = compiler.lower_external(ir, sizes["scratch"], stream_head=True)
    require(parameters == embedded_parameters(source.decode("ascii")) and plan["stream_head"]
            and all(plan[k] == ir["lowering"][k] for k in ("ring_sizes", "workspace_bytes", "activation_buffer_bytes")),
            "GPIO lowering differs from stream-head")
    result.update(cli_sha256=sha(source), lowering=plan, parameter_sha256=sha(parameters),
                  memory=compiler.check_target_memory(plan, sizes["scratch"], sizes["DMEM"]))
    (work / "model.c").write_bytes(code.encode("ascii"))
    write_input_header(work, plan, parameters, sample, truth)
    sdk = ROOT / "packages/fault-sdk"
    nn = ROOT / "packages/fault-nn"
    app = work / "app"
    app.mkdir()
    rom, symbols = module_at("sdk", sdk / "build_soc.py").build(
        ROOT, app, execute, "riscv64-unknown-elf", profile, application=ROOT / "examples/scenario-b/gpio_model.c",
        extra_sources=(work / "model.c", work / "scenario_input.h", nn / "fault_nn.c", nn / "fault_nn.h",
                       sdk / "fault_v_isa.h"), compiler_runtime=True, cflags=("-DFAULT_NN_V1_PACKED",))
    firmware = module_at("firmware", sdk / "firmware.py")
    package = firmware.pack((app / "firmware.elf").read_bytes(), profile, lock)
    (app / "firmware.fvp").write_bytes(package)
    manifest, image = firmware.inspect(package, profile, lock)
    require(image == rom, "packaging changed firmware")
    packet = module_at("uart", sdk / "uart_boot.py").encode_packet(rom, profile)
    result.update(firmware_sha256=sha(rom), package_sha256=sha(package), uart_sha256=sha(packet),
                  elf_sections=manifest["segments"])
    fmt = f"<{len(truth['logits'])}iBB"
    uart = pack(fmt, *truth["logits"], truth["class"], ord("N"))
    boot = dict(halt=[9, symbols["halt"], 0], output=dict(program_status=1, gpio_out=7, uart_data=ord("N")),
                uart=list(uart), dma=[], stack_writes=None)
    run_rtl(SimpleNamespace(hardware=HW), work, profile, lock, packet, [boot] * 2, result, uart_clks=16,
            run_clks=600_000_000, timing_cases=1, sim_timeout=1800, gpio_payload=parameters + sample,
            verilator_wsl="Ubuntu-D", uart_bytes=len(uart), trace_scratch=True)
    result.update(verify_stack(profile, manifest, result["rtl_stack_ranges"]))
    weights = plan["scratch_weight_bytes"]
    total = weights + plan["workspace_bytes"]
    for mask, obs in zip(result["rtl_scratch_masks"], result["rtl_observations"], strict=True):
        require(len(mask) == 1024 and int(mask, 16) == (1 << total) - 1, "scratch write footprint mismatch")
        *logits, prediction, marker = unpack(fmt, bytes(obs["uart"]))
        obs.update(logits=logits, scratch_written_bytes=int(mask, 16).bit_count(), **{"class": prediction})
        require(logits == truth["logits"] and prediction == truth["class"] and marker == ord("N"), "UART mismatch")
    result.update(compared_rtl_boots=2, exit=0)


def main():
    os.environ["TMPDIR"] = "."
    os.environ["WSLENV"] = "TMPDIR:" + os.environ.get("WSLENV", "")
    run = datetime.now(timezone.utc).strftime("o06-rtl-%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    print(run, flush=True)
    local, out = ROOT / ".tooling" / run, ROOT / "evidence" / run
    local.mkdir(parents=True)
    out.mkdir()
    profile, lock = load_profile("fv1-asic-core")
    report = dict(run_id=run, exit=1, command="python -B tests/run_o06_rtl.py", evidence_level="SIM",
                  hardware_commit=profile["hardware_commit"], contract_sha256=lock["contract_sha256"],
                  target=profile["id"], prior=PRIOR, prior_sha256=PIN, host=HOST, host_sha256=HOST_SHA,
                  models={name: {"exit": 1} for name in MODELS})
    report["sources_sha256"] = {p: sha((ROOT / p).read_bytes()) for p in (
        "tests/run_o06_rtl.py", "tests/run_soc_dma.py", "tests/run_scenario_b_gpio.py", "tests/run_rtl.py",
        "fv.py", "packages/fault-cc/native.py", "packages/fault-cc/native_stream.c", "packages/fault-sdk/build_soc.py",
        "examples/scenario-b/gpio_model.c", "packages/fault-nn/fault_nn.c")}

    def run_model(name):
        work = local / name
        work.mkdir()
        result = report["models"][name]
        try:
            measure(work, name, profile, lock, result)
        except Exception as exc:
            result["error"] = repr(exc)
        files = result["files_sha256"] = {}
        for path in sorted(work.glob("**/*")):
            if not path.is_file() or "obj_dir" in path.parts:
                continue
            if path.name not in ("model.c", "scenario_input.h", "firmware.fvp", "configured_soc_bench.sv",
                                 "verilator-run.stdout", "gcc-version.stdout", "verilator-version.stdout") and (
                    path.suffix not in (".json", ".stderr") or path.name == "model.json" or not path.stat().st_size):
                continue
            key = path.relative_to(local).as_posix()
            (out / key).parent.mkdir(parents=True, exist_ok=True)
            data = path.read_bytes()
            (out / key).write_bytes(data)
            files[key] = sha(data)
        print(name, result.get("error", result["exit"]), flush=True)

    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(run_model, MODELS))
    report["exit"] = max(m["exit"] for m in report["models"].values())
    (out / "receipt.json").write_bytes((json.dumps(report, indent=2) + "\n").encode())
    return report["exit"]


if __name__ == "__main__":
    raise SystemExit(main())
