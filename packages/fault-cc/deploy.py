"""Compile a canonical exact ONNX network into a v1 GPIO lab firmware package."""
from pathlib import Path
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


def applied_kernels(widths, backend):
    """Describe the code path fault_nn.c takes for each dot width under the chosen build flag."""
    if backend != "packed":
        return {"requantize": "scalar", "dot": {str(w): {"dot4_issues": 0, "scalar_lanes": w} for w in sorted(widths)}}
    return {"requantize": "RQNT8",
            "dot": {str(w): {"dot4_issues": w // 4, "scalar_lanes": w % 4} for w in sorted(widths)}}


def compile_model(root, model, input_path, work, profile, lock, sha, backend):
    if profile["id"] != "fv1-asic-core":
        raise ValueError("canonical ONNX deployment requires the v1 ASIC target")
    ir = import_model(model)
    count = ir["input_window"]
    sample = read_bounded(input_path, count)
    if len(sample) != count:
        raise ValueError(f"one fixed window requires exactly {count} signed INT8 bytes")
    limits = {item["name"]: item["size"] for item in profile["memory_map"]}
    source, lowering, parameters = lower_external(ir, limits["scratch"])
    memory = check_target_memory(lowering, limits["scratch"], limits["DMEM"])
    # The dot kernel may receive either side of a ring split as well as a whole ring.
    widths = {tap * layer["input_channels"] for layer in ir["convs"] for tap in range(1, layer["taps"] + 1)}
    widths.add(len(ir["fc1"]["bias"]))
    kernel = {str(width): select(profile, lock, "dot", (width,)) for width in sorted(widths)}
    custom = {item["name"] for item in profile["isa"]["custom"]}
    if backend == "packed" and not {"DOT4", "RQNT8"} <= custom:
        raise ValueError("packed deployment requires DOT4 and RQNT8")
    cflags = ("-save-temps=obj",)
    if backend == "packed":
        cflags += ("-DFAULT_NN_V1_PACKED",)
    work = work.resolve()
    try:
        work.mkdir()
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
              "kernel": {"backend": backend, "dot_width_decisions": kernel,
                         "selection": "explicit packed request" if backend == "packed" else "scalar fallback",
                         "applied": applied_kernels(widths, backend)},
              "gpio": {"parameter_bytes": len(parameters), "sample_bytes": count, "input_sha256": sha(sample)},
              "uart": {"encoding": "little-endian int32 logits, uint8 class, N terminal marker",
                       "bytes": 4 * len(ir["classes"]) + 2},
              "segments": manifest["segments"], "symbols": symbols,
              "files_sha256": {p.name: sha(p.read_bytes()) for p in sorted(work.iterdir()) if p.is_file()}}
    return result
