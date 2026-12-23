"""Build the integrated FaultOS application (two trained classifiers and a non-AI task) for the v1 ASIC."""
import json
from pathlib import Path

MIXES = {"balanced": (128, 128), "speech_first": (192, 64), "bearing_first": (64, 192)}
POLICIES = ("round_robin", "priority_aging")


def prepare_inference(path, folder, sha):
    """Write models.h from a model-fit receipt after recomputing every stored tune logit."""
    receipt = json.loads(path.read_bytes())
    raw = path.with_name("models.json").read_bytes()
    if receipt["exit"] or sha(raw) != receipt["files_sha256"]["models.json"]:
        raise ValueError("training export identity check failed")
    trained = json.loads(raw)
    if trained["format"] != "faultos-engineering-linear/1" or trained["features"] != 8:
        raise ValueError("unsupported runtime model format")

    def words(values):
        if len(values) != 8 or any(type(value) is not int or not -128 <= value < 128 for value in values):
            raise ValueError("runtime vectors must be exactly eight signed INT8 values")
        return [int.from_bytes(bytes(value & 255 for value in values[i:i + 4]), "little") for i in (0, 4)]

    def table(name, data):
        lines.append(f"const uint32_t {name}[][2] = {{")
        for row in data:
            lines.append("    { " + ", ".join(f"{word:#010x}u" for word in words(row)) + " },")
        lines.append("};")

    def vector(ctype, name, data):
        lines.append(f"static const {ctype} {name}[] = {{ " + ", ".join(map(str, data)) + " };")

    lines, definitions, models = [], [], []
    for index, key in enumerate(("speech", "bearing")):
        model = trained["models"][key]
        weights, vectors, bias = model["weights"], model["vectors"], model["bias"]
        classes = len(bias)
        if (not 1 < classes <= 8 or len(weights) != classes or not vectors
                or any(type(base) is not int or abs(base) + 8 * 128 * 128 >= 2**31 for base in bias)):
            raise ValueError("runtime classifier dimensions are inconsistent")
        expected, winners = [], []
        for item in vectors:
            logits = [base + sum(x * w for x, w in zip(item["input"], row, strict=True))
                      for base, row in zip(bias, weights, strict=True)]
            if logits != item["logits"] or logits.index(max(logits)) != item["class"]:
                raise ValueError("frozen tune values do not match independently computed integers")
            expected.extend(logits)
            winners.append(item["class"])
        table(f"input_{index}", [item["input"] for item in vectors])
        table(f"weight_{index}", weights)
        vector("int32_t", f"bias_{index}", bias)
        vector("int32_t", f"expected_{index}", expected)
        vector("uint8_t", f"winner_{index}", winners)
        definitions.append(f"    {{ input_{index}, weight_{index}, bias_{index}, expected_{index}, winner_{index}, "
                           f"{len(vectors)}, {classes} }},")
        models.append(model)
    lines.extend(("static const model_spec models[MODEL_COUNT] = {", *definitions, "};"))
    (folder / "models.h").write_text("\n".join(lines) + "\n", encoding="ascii", newline="\n")
    return models, sha(raw)


def build_inference(root, models_receipt, work, profile, lock, sha, policy="round_robin", mix="balanced"):
    """Compile examples/cooperative-runtime/inference.c into a v1 package. Completion prints 'I' on UART."""
    import sys
    sys.path.insert(0, str(root / "packages/fault-sdk"))
    from build_local import compile_command
    from build_soc import build
    from firmware import MAX_ELF, inspect, pack, read_bounded

    if profile["id"] != "fv1-asic-core":
        raise ValueError("the FaultOS application requires the v1 ASIC target")
    if policy not in POLICIES or mix not in MIXES:
        raise ValueError("unknown scheduling policy or workload mix")
    work = Path(work).resolve()
    try:
        work.mkdir(parents=True)
    except FileExistsError as exc:
        raise ValueError(f"output directory already exists: {work}") from exc
    models, models_sha256 = prepare_inference(Path(models_receipt), work, sha)
    package = root / "packages/fault-os"
    speech, bearing = MIXES[mix]
    flags = ("-save-temps=obj", f"-DFV_OS_TEST_POLICY=FV_OS_{policy.upper()}",
             f"-DFV_OS_SPEECH_INPUTS={speech}", f"-DFV_OS_BEARING_INPUTS={bearing}")
    sources = (package / "fault_os.c", package / "fault_os.h", package / "fault_os_job.c", package / "fault_os_job.h",
               root / "packages/fault-sdk/fault_v_job.h", work / "models.h")
    rom, symbols = build(root, work, compile_command, "riscv64-unknown-elf", profile,
                         application=root / "examples/cooperative-runtime/inference.c",
                         extra_sources=sources, compiler_runtime=True, cflags=flags)
    raw = pack(read_bounded(work / "firmware.elf", MAX_ELF), profile, lock)
    manifest, packaged = inspect(raw, profile, lock)
    if rom != packaged:
        raise ValueError("linked IMEM and firmware package differ")
    (work / "firmware.fvp").write_bytes(raw)
    return {"target": profile["id"], "hardware_commit": profile["hardware_commit"],
            "contract_sha256": lock["contract_sha256"], "application": "faultos-integrated-inference",
            "policy": policy, "mix": mix, "inputs_per_model": {"speech": speech, "bearing": bearing},
            "models_sha256": models_sha256, "tune_vectors": [len(m["vectors"]) for m in models],
            "package_sha256": sha(raw), "rom_sha256": sha(rom), "entry": manifest["entry"], "symbols": symbols,
            "completion": {"uart_data": ord("I"), "gpio_out": 7, "program_status": 1},
            "files_sha256": {p.name: sha(p.read_bytes()) for p in sorted(work.iterdir()) if p.is_file()}}
