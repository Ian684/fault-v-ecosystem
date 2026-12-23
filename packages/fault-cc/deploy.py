"""Compile a canonical exact ONNX network into a v1 GPIO lab firmware package, and run that package."""
from pathlib import Path
from struct import unpack
from zlib import crc32

from build_local import compile_command
from build_soc import build
from firmware import MAX_ELF, MAX_PACKAGE, inspect, pack, read_bounded
from kernel_plan import select
from native_onnx import import_model
from native import check_target_memory, lower_external
from uart_boot import encode_packet


def explain(package_path, profile, lock, read_json, sha):
    manifest = read_json(read_bounded(package_path.parent / "deployment.json", 8 << 20))
    if (manifest["target"] != profile["id"] or manifest["contract_sha256"] != lock["contract_sha256"]
            or manifest["hardware_commit"] != profile["hardware_commit"]):
        raise ValueError("deployment target differs from the locked target")
    if package_path.name != "firmware.fvp":
        raise ValueError("expected the deployment's firmware.fvp")
    artifacts = manifest["files_sha256"]
    if not {"firmware.fvp", "firmware.elf", "model.c", "uart.bin", "gpio-input.bin"} <= artifacts.keys():
        raise ValueError("deployment manifest omits required artifacts")
    folder = package_path.parent.resolve()
    for name, digest in artifacts.items():
        artifact = (folder / name).resolve(strict=True)
        if Path(name).name != name or artifact.parent != folder or sha(read_bounded(artifact, 8 << 20)) != digest:
            raise ValueError(f"deployment artifact identity differs: {name}")
    package, _ = inspect(read_bounded(package_path, MAX_PACKAGE), profile, lock)
    if package["segments"] != manifest["segments"]:
        raise ValueError("deployment linker segments differ from the firmware package")
    return manifest


def run_model(package_path, manifest, profile, lock, sha):
    """The compiled package on FaultSim with clock cycles: UART results, and where the time goes."""
    from soc import LabInput, boot_words
    from v1_timed import Spent, TimedBus, report, run

    raw = read_bounded(package_path, MAX_PACKAGE)
    package, rom = inspect(raw, profile, lock)
    bus = TimedBus(profile, trace_jobs=False)
    bus.gpio_input = LabInput((package_path.parent / "gpio-input.bin").read_bytes())
    spent = Spent(bus)
    # The longest archived network (packed, 0.5 s of audio) retires 22 million instructions.
    retired, halt = run(boot_words(rom, profile), bus, base=package["entry"], max_steps=1 << 27, retire=spent.retire)
    classes, sent = manifest["ir"]["classes"], bytes(bus.uart)
    if halt[0] != 9 or bus.output.get("program_status") != 1 or len(sent) != manifest["uart"]["bytes"] or sent[-1:] != b"N":
        raise ValueError(f"the package did not finish: halt {halt}, output {bus.output}")
    *logits, winner = unpack(f"<{len(classes)}iB", sent[:-1])
    functions = spent.by_function({name: address for name, address in manifest["symbols"].items() if address < len(rom)})
    timing = report(bus, sha(raw))
    lab = sum(functions.get(name, 0) for name in ("read_byte", "fv_native_read_block", "fv_native_read_sample"))
    return {"target": profile["id"], "package_sha256": sha(raw), "backend": manifest["kernel"]["backend"],
            "logits": logits, "class": classes[winner], "retirements": retired,
            "network_cycles": sum(functions.values()) - lab, "lab_input_cycles": lab,
            "cycles_by_function": functions, "timing": timing}


def applied_kernels(widths, backend):
    """Describe the code path fault_nn.c takes for each dot width under the chosen build flag."""
    if backend != "packed":
        return {"requantize": "scalar", "dot": {str(w): {"dot4_issues": 0, "scalar_lanes": w} for w in sorted(widths)}}
    return {"requantize": "RQNT8",
            "dot": {str(w): {"dot4_issues": w // 4, "scalar_lanes": w % 4} for w in sorted(widths)}}


REQUIRED = {"scalar": set(), "packed": {"DOT4", "RQNT8"},
            "engine": {"DOT4", "DOT4ACC", "MUL16", "MAC16", "ADDSAT", "RQNT8"}}


def compile_model(root, model, input_path, work, profile, lock, sha, backend):
    if profile["id"] != "fv1-asic-core":
        raise ValueError("canonical ONNX deployment requires the v1 ASIC target")
    ir = import_model(model)
    count = ir["input_window"]
    sample = read_bounded(input_path, count)
    if len(sample) != count:
        raise ValueError(f"one fixed window requires exactly {count} signed INT8 bytes")
    limits = {item["name"]: item["size"] for item in profile["memory_map"]}
    engine = backend == "engine"
    source, lowering, parameters = lower_external(ir, limits["scratch"], engine=engine)
    memory = check_target_memory(lowering, limits["scratch"], limits["DMEM"])
    missing = REQUIRED[backend] - {item["name"] for item in profile["isa"]["custom"]}
    if missing:
        raise ValueError(f"{backend} deployment requires {', '.join(sorted(missing))}")
    kernel = {"backend": backend}
    if engine:
        kernel.update(selection="explicit engine request", applied={"requantize": "RQNT8", "layers": lowering["engine"]})
    else:
        # The dot kernel may receive either side of a ring split as well as a whole ring.
        widths = {tap * layer["input_channels"] for layer in ir["convs"] for tap in range(1, layer["taps"] + 1)}
        widths.add(len(ir["fc1"]["bias"]))
        kernel.update(dot_width_decisions={str(width): select(profile, lock, "dot", (width,)) for width in sorted(widths)},
                      selection="explicit packed request" if backend == "packed" else "scalar fallback",
                      applied=applied_kernels(widths, backend))
    cflags = ("-save-temps=obj",)
    if backend != "scalar":
        cflags += ("-DFAULT_NN_V1_PACKED",)
    if engine:
        cflags += ("-DFV_GPIO_FAST",)
    work = work.resolve()
    try:
        work.mkdir(parents=True)
    except FileExistsError as exc:
        raise ValueError(f"output directory already exists: {work}") from exc
    generated = work / "model.c"
    generated.write_text(source, encoding="ascii", newline="\n")
    header = work / "scenario_input.h"
    header.write_text(f"""#define PARAMETER_CRC 0x{crc32(parameters):08x}u
#define INPUT_CRC 0x{crc32(sample):08x}u
#define INPUT_COUNT {count}u
#define CLASS_COUNT {len(ir['classes'])}u
#define PARAMETER_SCRATCH {lowering['scratch_weight_bytes']}u
#define WORKSPACE_BYTES {lowering['workspace_bytes']}u
""", encoding="ascii", newline="\n")
    nn = root / "packages/fault-nn"
    rom, symbols = build(root, work, compile_command, "riscv64-unknown-elf", profile,
                         application=root / "examples/scenario-b/gpio_model.c",
                         extra_sources=(generated, header, nn / "fault_nn.c", nn / "fault_nn.h",
                                        *((nn / "fault_nn_v1.c", nn / "fault_nn_v1.h") if engine else ()),
                                        root / "packages/fault-sdk/fault_v_isa.h"),
                         compiler_runtime=True, cflags=cflags)
    package = pack(read_bounded(work / "firmware.elf", MAX_ELF), profile, lock)
    manifest, packaged = inspect(package, profile, lock)
    if rom != packaged:
        raise ValueError("packaged IMEM differs from linked IMEM")
    packet, stream = encode_packet(rom, profile), parameters + sample
    for filename, payload in (("firmware.fvp", package), ("uart.bin", packet), ("gpio-input.bin", stream)):
        (work / filename).write_bytes(payload)
    result = {"target": profile["id"], "contract_sha256": lock["contract_sha256"],
              "hardware_commit": profile["hardware_commit"], "ir": ir, "lowering": lowering, "memory": memory,
              "kernel": kernel,
              "gpio": {"parameter_bytes": len(parameters), "sample_bytes": count, "input_sha256": sha(sample)},
              "uart": {"encoding": "little-endian int32 logits, uint8 class, N terminal marker",
                       "bytes": 4 * len(ir["classes"]) + 2},
              "segments": manifest["segments"], "symbols": symbols,
              "files_sha256": {p.name: sha(p.read_bytes()) for p in sorted(work.iterdir()) if p.is_file()}}
    return result
