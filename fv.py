"""Fault-V Ecosystem local command line."""
import argparse
import hashlib
import importlib.util
import json
from itertools import islice, zip_longest
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import traceback

ROOT = Path(__file__).resolve().parent
CONTRACTS = ROOT / "contracts"
TARGETS = {"fv1-asic-core", "fv1-fpga-demo"}
CAPABILITIES = {"interrupt", "csr", "compressed", "hardware_m", "physical_debug",
                "arbitrary_board_firmware", "cycle_model"}
ADDRESS_LIMIT = 1 << 32
WSL = os.environ.get("FAULT_V_WSL", "Ubuntu-D")  # Windows only: the distribution that has the RISC-V GCC
V2_STEPS = 100_000_000                           # longest v2 sim run, a few minutes


def sha(data):
    return hashlib.sha256(data).hexdigest()


def use(*packages):
    """Make the modules of these packages importable; the first one is searched first."""
    sys.path[:0] = [str(ROOT / "packages" / name) for name in packages]
    if str(ROOT) not in sys.path:                    # an installed fv: the packages import this file as "fv"
        sys.path.append(str(ROOT))


def hex_words(path):
    """32-bit words of a hex text file; a larger or negative word is refused, never cut to fit."""
    words = [int(word, 16) for word in path.read_text(encoding="ascii").split()] if path else []
    if any(not 0 <= word < ADDRESS_LIMIT for word in words):
        raise ValueError(f"{path.name}: every word must be a hex value of at most 32 bits")
    return words


def read_json(data):
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError(f"duplicate JSON key: {key}")
            result[key] = value
        return result
    return json.loads(data, object_pairs_hook=unique)


def load_profile(target, directory=CONTRACTS):
    if target not in TARGETS:
        raise ValueError(f"UNSUPPORTED_TARGET: {target}")
    registry = read_json((directory / "target.lock.json").read_bytes())
    locks = {entry["id"]: entry for entry in registry["targets"]}
    if len(registry["targets"]) != len(TARGETS) or set(locks) != TARGETS:
        raise ValueError("invalid target registry")
    raw = (directory / f"{target}.json").read_bytes()
    lock = locks[target]
    if sha(raw) != lock["contract_sha256"]:
        raise ValueError(f"ABI_MISMATCH: {target} contract hash")
    profile = read_json(raw)
    if (profile["id"] != target or profile["hardware_commit"] != registry["hardware_commit"]
            or not re.fullmatch("[0-9a-f]{40}", registry["hardware_commit"])):
        raise ValueError("ABI_MISMATCH: target or commit identity")
    validate_profile(profile)
    return profile, lock


def validate_profile(profile):
    if profile["schema_version"] != "1.0.0" or profile["derived"] is not True:
        raise ValueError("unsupported profile schema")
    if set(profile["capabilities"]) != CAPABILITIES or any(
            value is not False for value in profile["capabilities"].values()):
        raise ValueError("unsupported capability declaration")
    previous_end = 0
    names = set()
    for region in sorted(profile["memory_map"], key=lambda item: item["base"]):
        base, size, align = (region[key] for key in ("base", "size", "alignment"))
        if (any(type(n) is not int for n in (base, size, align)) or align != 4
                or base < previous_end or size <= 0 or base % align or size % align
                or base + size > ADDRESS_LIMIT or region["name"] in names):
            raise ValueError(f"invalid or overlapping region: {region}")
        names.add(region["name"])
        previous_end = base + size
    imem = next(region for region in profile["memory_map"] if region["name"] == "IMEM")
    asic = profile["id"] == "fv1-asic-core"
    kind = "uart_crc32" if asic else "fixed_rom"
    if (profile["boot_protocol"]["kind"] != kind or imem["loader_writable"] is not asic
            or profile["boot_protocol"]["arbitrary_board_firmware"] is not False
            or (asic and profile["boot_protocol"]["max_words"] * 4 != imem["size"])):
        raise ValueError("inconsistent boot capability")
    isa = profile["isa"]
    if isa["xlen"] != 32 or isa["endianness"] != "little" or isa["reset_pc"] != imem["base"]:
        raise ValueError("inconsistent ISA")
    keys = [(op["opcode"], op["funct7"], op["funct3"]) for op in isa["custom"]]
    encodings = {(11, 0, i) for i in range(4)} | {(11, 1, i) for i in range(8)}
    if len(keys) != len(encodings) or set(keys) != encodings:
        raise ValueError("invalid custom encodings")
    mmio_regions = {r["name"]: r for r in profile["memory_map"] if r["access"] == "mmio"}
    mmio = profile["mmio"]
    for key, region in (("dma_base", "dma"), ("accelerator_base", "accelerator"),
                        ("uart_data", "uart"), ("gpio_out", "gpio"), ("program_status", "status")):
        if mmio[key] != mmio_regions[region]["base"]:
            raise ValueError(f"inconsistent MMIO base: {key}")
    if sorted(mmio["job_offsets"].values()) != list(range(0, 32, 4)):
        raise ValueError("invalid job register offsets")


def verify_sources(profile, lock, hardware):
    for path, expected in lock["source_sha256"].items():
        data = hardware_blob(hardware, profile["hardware_commit"], path)
        if sha(data) != expected:
            raise ValueError(f"ABI_MISMATCH: source {path}")
    for topic in profile["source_map"].values():
        for reference in topic["references"]:
            path, _, symbol = reference.partition("#")
            if path not in lock["source_sha256"] or (symbol and symbol.encode() not in
                    hardware_blob(hardware, profile["hardware_commit"], path)):
                raise ValueError(f"invalid source reference: {reference}")
    return len(lock["source_sha256"])


def verify_v2_targets(hardware, directory=CONTRACTS):
    """Check each locked 2.0 target manifest; these are not build targets until adopted (spec 144)."""
    registry = read_json((directory / "target.lock.json").read_bytes())
    result = {}
    for entry in registry.get("v2_targets", []):
        name = entry["manifest"]
        if Path(name).name != name or entry["status"] not in {"APPROVED_STAGED", "ACTIVE"}:
            raise ValueError(f"invalid 2.0 target entry: {entry['id']}")
        # An ACTIVE entry must name its activation decision and the passing board receipt it rests on.
        activation = entry.get("activation") or {}
        if entry["status"] == "ACTIVE" and not (activation.get("adr") and activation.get("board_receipt")
                                                and activation.get("rtl_receipts")):
            raise ValueError(f"invalid 2.0 target entry: {entry['id']} is ACTIVE without activation evidence")
        if entry["status"] == "ACTIVE":
            pinned = activation.get("receipt_sha256") or {}
            adr = ROOT / str(activation["adr"])
            if not (isinstance(activation["rtl_receipts"], list) and adr.is_file() and adr.is_relative_to(ROOT / "docs/adr")):
                raise ValueError(f"invalid 2.0 target entry: {entry['id']} activation ADR or receipt list")
            for run in [activation["board_receipt"], *activation["rtl_receipts"]]:
                path = ROOT / "evidence" / Path(run).name / "receipt.json"
                raw = path.read_bytes() if path.is_file() else b"{}"
                done = read_json(raw)
                # Each receipt is pinned by hash, so editing it in place breaks the activation.
                if (pinned.get(run) != sha(raw) or done.get("exit") != 0
                        or done.get("contract_sha256") != entry["contract_sha256"]
                        or done.get("hardware_commit") != entry["hardware_commit"]):
                    raise ValueError(f"invalid 2.0 target entry: activation receipt {run} does not pass on this target")
            board = read_json((ROOT / "evidence" / Path(activation["board_receipt"]).name / "receipt.json").read_bytes())
            if board.get("evidence_level") != "BOARD_MEASURED" or board.get("target") != entry["id"]:
                raise ValueError(f"invalid 2.0 target entry: {entry['id']} board receipt is not a board run of this target")
        raw = (directory / name).read_bytes()
        if sha(raw) != entry["contract_sha256"]:
            raise ValueError(f"ABI_MISMATCH: {entry['id']} manifest hash")
        manifest = read_json(raw)
        if (manifest["id"] != entry["id"] or manifest["status"] != "APPROVED"
                or manifest["owner_approval"]["approved"] is not True
                or manifest["hardware_commit"] != entry["hardware_commit"]):
            raise ValueError(f"ABI_MISMATCH: {entry['id']} identity or approval")
        matches = None
        if hardware:
            matches = hardware_blob(hardware, entry["manifest_commit"], entry["manifest_path"]) == raw
            if not matches:
                raise ValueError(f"ABI_MISMATCH: {entry['id']} differs from the hardware commit")
        result[entry["id"]] = {"status": entry["status"], "sha256": entry["contract_sha256"],
                               "hardware_commit": entry["hardware_commit"], "matches_hardware_git": matches}
    return result


def hardware_blob(hardware, commit, path):
    return subprocess.check_output(["git", "-C", str(hardware), "show", f"{commit}:{path}"], timeout=45)


def probe(argv, timeout=30):
    try:
        proc = subprocess.run(argv, capture_output=True, timeout=timeout, check=False)
        def decode(raw):
            return raw.decode("utf-16le" if b"\x00" in raw[:100] else "utf-8", errors="replace")
        return {"command": argv, "exit": proc.returncode, "stdout": decode(proc.stdout),
                "stderr": decode(proc.stderr)}
    except subprocess.TimeoutExpired as exc:
        return {"command": argv, "exit": None, "code": "TIMEOUT", "stdout": "", "stderr": str(exc)}
    except OSError as exc:
        return {"command": argv, "exit": None, "code": "TOOL_MISSING", "stdout": "", "stderr": str(exc)}


def doctor(wsl, vivado):
    tools = {name: probe([shutil.which(name) or name, "--version"]) for name in
             ("git", "python", "riscv64-unknown-elf-gcc", "clang", "spike", "verilator", "iverilog", "yosys",
              "sby", "z3", "docker", "openroad", "librelane")}
    if sys.platform == "win32":
        tools["wsl"] = probe(["wsl.exe", "--list", "--verbose"])
        names = ["iverilog", "vvp", "gcc", "riscv64-unknown-elf-gcc", "clang", "ld.lld",
                 "spike", "verilator", "yosys", "sby", "z3", "docker", "openroad", "librelane"]
        tools["wsl_tools"] = {name: probe(["wsl.exe", "-d", wsl, "--", "which", name]) for name in names}
        if tools["wsl_tools"]["iverilog"]["exit"] == 0:
            tools["wsl_iverilog_version"] = probe(["wsl.exe", "-d", wsl, "--", "iverilog", "-V"])
    if vivado:
        launcher = str(Path(vivado) / ("vivado.bat" if sys.platform == "win32" else "vivado"))
        tools["vivado"] = probe([launcher, "-version"])
    # The report itself succeeds; every tool that could not be run is listed
    # as a blocker with a §13 error code (a WSL `which` miss counts as missing).
    blockers = {}
    for name, result in tools.items():
        if name == "wsl_tools":
            blockers.update({f"wsl:{tool}": entry.get("code", "TOOL_MISSING")
                             for tool, entry in result.items() if entry["exit"] != 0})
        elif result["exit"] is None:
            blockers[name] = result["code"]
    return {"host": sys.platform, "python": sys.version, "tools": tools, "blockers": blockers}


def v2_manifest(registry, entry):
    """A 2.0 target's manifest, with the sections that it leaves to fv2-pynq-k4_75 filled in, and their names."""
    manifest = read_json((CONTRACTS / entry["manifest"]).read_bytes())
    missing = [section for section in ("stream", "counters") if section not in manifest]
    if missing:
        default = next(item for item in registry["v2_targets"] if item["id"] == "fv2-pynq-k4_75")
        shared = read_json((CONTRACTS / default["manifest"]).read_bytes())
        manifest.update({section: shared[section] for section in missing})
    return manifest, missing


def staged_v2_target(target, allow):
    """The locked 2.0 manifest; while not ACTIVE it is served only on explicit request (spec 144)."""
    registry = read_json((CONTRACTS / "target.lock.json").read_bytes())
    entry = next((item for item in registry.get("v2_targets", []) if item["id"] == target), None)
    if entry is None:
        raise ValueError(f"UNSUPPORTED_TARGET: {target}")
    verify_v2_targets(None)
    if entry["status"] != "ACTIVE" and not allow:
        raise ValueError(f"UNSUPPORTED_TARGET: {target} is {entry['status']}; pass --allow-staged-target")
    return entry, v2_manifest(registry, entry)[0]


def linux_tools(folder, *paths):
    """Command prefix that runs a Linux tool in this folder, and the paths as that tool sees them (WSL on Windows)."""
    if sys.platform != "win32":
        return [], [str(path) for path in paths]

    def translate(path):
        done = probe(["wsl", "-d", WSL, "--", "wslpath", "-a", path.resolve().as_posix()], 60)
        if done["exit"] != 0:
            raise ValueError(f"WSL distribution {WSL} did not answer; FAULT_V_WSL can name another one. "
                             + (done["stderr"] or done["stdout"]).strip())
        return done["stdout"].strip()
    return ["wsl", "-d", WSL, "--cd", translate(folder), "--"], [translate(path) for path in paths]


def native_model(path):
    use("fault-cc")
    import native
    import native_onnx
    return (native_onnx if path.suffix == ".onnx" else native).import_model(path)


def import_trained(args):
    use("fault-cc")
    from trained_onnx import MAX_FILE, convert, load
    with args.model.open("rb") as stream:
        raw = stream.read(MAX_FILE + 1)
    network, report = convert(raw, args.data and load(args.data), args.classes and args.classes.split(","))
    with args.output.open("x", encoding="ascii", newline="\n") as stream:
        json.dump(network, stream)
    return {"network_sha256": sha(args.output.read_bytes()), **report}


def compile_v2(args, entry, manifest):
    ir = native_model(args.model)
    import lower_v2
    if not 1 <= args.hops <= 4096:
        raise ValueError("hops must be between 1 and 4096")
    flags, epoch_at, ranges = lower_v2.variant(ir, args.variant, args.hop, args.hops)
    fv2c, build = lower_v2.bound_tools(manifest)
    out = args.output_dir
    out.mkdir(parents=True, exist_ok=False)
    (out / "model.json").write_text(json.dumps(lower_v2.lower(ir)), encoding="ascii")
    proc = subprocess.run([sys.executable, "-B", str(fv2c), str(out / "model.json"), str(out), f"--hop={args.hop}"],
                          capture_output=True, timeout=300)
    (out / "fv2c.stdout").write_bytes(proc.stdout)
    (out / "fv2c.stderr").write_bytes(proc.stderr)
    if proc.returncode:
        raise ValueError(f"fv2c refused the model: {proc.stdout.decode(errors='replace')[-300:]}"
                         f"{proc.stderr.decode(errors='replace')[-300:]}")
    linux, paths = linux_tools(out, build, out)
    proc = subprocess.run([*linux, "bash", *paths, flags, "2048"], capture_output=True, timeout=300)
    (out / "firmware.stdout").write_bytes(proc.stdout)
    (out / "firmware.stderr").write_bytes(proc.stderr)
    if proc.returncode:
        raise ValueError(f"fw2 build failed: {proc.stderr.decode(errors='replace')[-400:]}")
    text = (out / "fw.imem.bin").read_bytes()
    text += b"\0" * (-len(text) % 4)
    imem = [int.from_bytes(text[i:i + 4], "little") for i in range(0, len(text), 4)]
    dmem = [int(line, 16) for line in (out / "dmem.hex").read_text(encoding="ascii").split()]
    data = (out / "fw.data.bin").read_bytes()
    data += b"\0" * (-len(data) % 4)
    base = len(dmem) - 2048 // 4
    for i in range(0, len(data), 4):
        if dmem[base + i // 4]:
            raise ValueError("model image overlaps the firmware region")
        dmem[base + i // 4] = int.from_bytes(data[i:i + 4], "little")
    scratch = [int(line, 16) for line in (out / "scratch.hex").read_text(encoding="ascii").split()]
    mem = {name: int(item[0], 16) for name, item in manifest["abi"]["memory_map"].items()}
    if len(imem) * 4 > manifest["abi"]["memory_map"]["imem"][1] or (len(dmem), len(scratch)) != (4096, 1024):
        raise ValueError("compiled images do not fit the 2.0 memory map")
    program_words = len(imem)
    # Write the whole IMEM: a stray jump past the program then halts on an illegal (zero) word instead of running
    # code a previous boot left behind. This is also the image the RTL study and the board ran.
    imem += [0] * (manifest["abi"]["memory_map"]["imem"][1] // 4 - len(imem))
    loads = ([(mem["imem"] + 4 * i, w) for i, w in enumerate(imem)]
             + [(mem["dmem"] + 4 * i, w) for i, w in enumerate(dmem)]
             + [(mem["scratchpad"] + 4 * i, w) for i, w in enumerate(scratch)])
    (out / "load.hex").write_text("".join(f"{a:08x} {w:08x}\n" for a, w in loads), encoding="ascii", newline="\n")
    image = {"target": entry["id"], "contract_sha256": entry["contract_sha256"], "target_status": entry["status"],
             "model_source_sha256": ir["source_sha256"], "variant": args.variant, "firmware_flags": flags,
             "hop": args.hop, "epoch_at": epoch_at, "classes": ir["classes"], "imem_words": program_words,
             "output_record": manifest["stream"]["output_record"],
             "host_feed": [list(item) for item in ranges], "load_sha256": sha((out / "load.hex").read_bytes())}
    (out / "image.json").write_text(json.dumps(image, indent=2) + "\n", encoding="ascii")
    return image


def check_v2(args, entry, manifest):
    """fv v2 check: everything between a trained network and the board, in one new folder."""
    use("fault-cc", "fault-nn")
    from check_v2 import check
    from trained_onnx import MAX_FILE, load
    out = args.output_dir
    out.mkdir(parents=True, exist_ok=False)
    with args.model.open("rb") as stream:
        raw = stream.read(MAX_FILE + 1)

    def compile_image(network, hop, variant):
        (out / "network.json").write_text(json.dumps(network), encoding="ascii")
        image = compile_v2(argparse.Namespace(model=out / "network.json", hop=hop, hops=16, variant=variant, output_dir=out / "image"),
                           entry, manifest)
        loads = [tuple(int(part, 16) for part in line.split()) for line in (out / "image/load.hex").read_text(encoding="ascii").splitlines()]
        return image, loads, read_json((out / "image/manifest.json").read_bytes())["budget"]

    report, _, files = check(raw, load(args.data), args.classes and args.classes.split(","), args.sample_rate, args.hop, args.variant,
                             compile_image, manifest, note=lambda step: print(f"step: {step}", file=sys.stderr, flush=True))
    for name in ("input.hex", "expected.hex"):
        if name in files:
            (out / name).write_text("".join(f"{word:08x}\n" for word in files[name]), encoding="ascii", newline="\n")
    if files:
        (out / "stamps.json").write_text(json.dumps(files["stamps.json"]) + "\n", encoding="ascii")
        report["load_sha256"] = sha((out / "image/load.hex").read_bytes())
    report = {"target": entry["id"], **report}
    (out / "report.json").write_text(json.dumps(report) + "\n", encoding="utf-8")
    return report, int(not report["ready"])


def run_v2(args):
    entry, manifest = staged_v2_target(args.target, args.allow_staged_target)
    use("fault-sim", "fault-sdk")
    if args.action == "compile":
        return compile_v2(args, entry, manifest), 0
    if args.action == "check":
        report, code = check_v2(args, entry, manifest)
        if "replay" in report:                          # the samples are in report.json
            report["replay"] = {key: value for key, value in report["replay"].items() if key not in ("samples", "hops")}
        return report, code
    if args.action in ("board-prepare", "board-ingest"):
        import v2_bundle
        if entry["id"] != v2_bundle.TARGET:
            raise ValueError("board bundles exist only for fv2-pynq-k4_75")
        if args.action == "board-prepare":
            return v2_bundle.prepare(args.image_dir, hex_words(args.input), args.mode, args.results, args.output_dir), 0
        result = v2_bundle.ingest(args.bundle_dir, args.jsonl, hex_words(args.expected))
        return result, 0 if result["verdict"] == "PASS" else 1
    if args.action == "build":
        import build_v2
        args.output_dir.mkdir(parents=True, exist_ok=False)
        names = []
        for source in args.sources:
            if source.suffix not in {".c", ".h", ".S"} or (args.output_dir / source.name).exists():
                raise ValueError(f"INVALID_INPUT: {source}")
            (args.output_dir / source.name).write_bytes(source.read_bytes())
            if source.suffix != ".h":
                names.append(source.name)
        (args.output_dir / "fault_v_isa.h").write_bytes((ROOT / "packages/fault-sdk/fault_v_isa.h").read_bytes())
        linux, _ = linux_tools(args.output_dir)

        def execute(argv, path, name, timeout=300):
            proc = subprocess.run(argv, cwd=path, capture_output=True, timeout=timeout)
            (path / f"{name}.stdout").write_bytes(proc.stdout)
            (path / f"{name}.stderr").write_bytes(proc.stderr)
            if proc.returncode:
                raise ValueError(f"{name} exited {proc.returncode}: {proc.stderr.decode(errors='replace')[-400:]}")
            return proc.stdout.decode(errors="replace")

        image, *_ = build_v2.build(args.output_dir, names, execute, manifest, entry, linux=linux)
        return image, 0
    from core import Machine
    from seq_v2 import CAUSES, hop_records
    from soc_v2 import V2Bus
    from v2_timed import ClockedBus, ClockedMachine, hop_times
    image = read_json((args.image_dir / "image.json").read_bytes())
    if (image["target"], image["contract_sha256"]) != (entry["id"], entry["contract_sha256"]):
        raise ValueError("ABI_MISMATCH: image built for a different target or contract")
    model = "entry" not in image                        # written by v2 compile: the bound firmware, started at reset
    if model and args.action == "debug":
        raise ValueError("v2 debug needs firmware from v2 build; run a compiled model with v2 sim")
    if not model and args.action in ("prove", "time"):
        raise ValueError(f"v2 {args.action} needs an image from v2 compile")
    start = image.get("entry", 0)
    loads = [tuple(int(part, 16) for part in line.split()) for line in
             (args.image_dir / "load.hex").read_text(encoding="ascii").splitlines()]
    if args.action == "time":
        ir = native_model(args.model)
        use("fault-nn")
        import time_v2
        if ir["source_sha256"] != image["model_source_sha256"]:
            raise ValueError("the image was compiled from another model")
        if args.sample_rate is not None and not 0 < args.sample_rate < float("inf"):
            raise ValueError("the sample rate must be a positive number")
        report = time_v2.report(ir, image, loads, manifest, args.sample_rate)
        return {"target": entry["id"], "load_sha256": sha((args.image_dir / "load.hex").read_bytes()), **report}, int(
            report["result"] != "BOUNDED" or not report.get("sensor", {"in_time": True})["in_time"])
    if args.action == "prove":
        ir = native_model(args.model)
        use("fault-nn")
        import prove_v2
        report, words = prove_v2.prove(ir, image, loads, manifest, args.hops)
        if words is not None and args.counterexample:
            with args.counterexample.open("x", encoding="ascii", newline="\n") as output:
                output.write("".join(f"{word:08x}\n" for word in words))
        return {"target": entry["id"], "load_sha256": sha((args.image_dir / "load.hex").read_bytes()),
                "model_source_sha256": ir["source_sha256"], **report}, int(report["result"] != "PROVEN")
    data = int(manifest["abi"]["memory_map"]["dmem"][0], 16)
    imem = [word for addr, word in loads if addr < data]
    inputs = hex_words(args.input)

    def machine(words, base):
        bus = (ClockedBus if model else V2Bus)(manifest, inputs)
        for addr, word in loads[len(imem):]:
            bus.memory.write(addr, word, 4)
        return ClockedMachine(words, bus, base) if model else Machine(words, bus, base, extensions={"zmmul"})

    if args.action == "debug":
        use("fault-debug")
        from firmware import read_bounded
        from session import code_listing, code_symbols, execute
        raw = b"".join(word.to_bytes(4, "little") for word in imem)
        symbols = code_symbols((args.image_dir / "symbols.stdout").read_text(encoding="utf-8"))
        listing = code_listing((args.image_dir / "disassembly.stdout").read_text(encoding="utf-8"), raw, start)
        profile = {"memory_map": manifest["abi"]["memory_map"]}
        commands = read_json(read_bounded(args.commands, 64 * 1024))
        return {"source": "faultsim", "target": entry["id"], "target_status": entry["status"],
                "results": execute(raw, start, profile, symbols, listing, commands, machine)}, 0
    limit = args.max_steps if args.max_steps is not None else V2_STEPS if model else 200_000
    if not 1 <= limit <= V2_STEPS:
        raise ValueError(f"max steps must be between 1 and {V2_STEPS}")
    built = machine(imem, start)
    bus = built.bus
    retired = sum(1 for _ in islice(iter(built.step, None), limit))
    if built.halt is None:
        raise ValueError(f"the program did not stop within {limit} instructions; --max-steps sets the limit")
    result = {"target": entry["id"], "halt": list(built.halt), "retired": retired, "program_status": bus.program_status,
              "consumed": bus.consumed, "output": [f"{word:08x}" for word in bus.output]}
    if not model:
        return result, int(built.halt[0] != 9)
    # A model's firmware never ends. Here it stops when it waits for more input than was given.
    waiting = built.halt[0] == 6 and built.halt[2] == bus.map["stream_io"][0]
    hops = hop_records(bus.output, image["classes"])
    times = hop_times(bus, len(image["classes"]) + 2)
    result.update(sequencer_error=CAUSES[bus.sequencer.cause], clock_mhz=manifest["board"]["fclk0_mhz"], sequencer_cycles=bus.working,
                  hops=[{**hop, "cycles": time} for hop, time in zip(hops, times)])
    return result, int(not waiting)


def run_firmware(args):
    use("fault-sim", "fault-sdk")
    from firmware import MAX_ELF, MAX_PACKAGE, inspect, pack, read_bounded

    profile, lock = load_profile(args.target)
    if args.command == "firmware":
        if args.action == "build":
            from build_local import build_local
            return build_local(ROOT, args.source, args.output_dir, profile, lock, sha), 0
        if args.action == "pack":
            raw = pack(read_bounded(args.elf, MAX_ELF), profile, lock)
            with args.output.open("xb") as output:
                output.write(raw)
        else:
            raw = read_bounded(args.package, MAX_PACKAGE)
        manifest, rom = inspect(raw, profile, lock)
        return {**manifest, "package_sha256": sha(raw), "rom_sha256": sha(rom),
                "segments": [{k: v for k, v in item.items() if k != "data_hex"}
                             for item in manifest["segments"]]}, 0

    raw = read_bounded(args.package, MAX_PACKAGE)
    manifest, rom = inspect(raw, profile, lock)
    if not 1 <= args.max_steps <= 2_000_000:
        raise ValueError("max steps must be between 1 and 2,000,000")
    from soc import WordBus, boot_words
    words = boot_words(rom, profile)
    header = {"type": "header", "schema": "fault-v-trace/1", "target": args.target,
              "contract_sha256": lock["contract_sha256"], "package_sha256": sha(raw)}
    timing = {"model": "functional", "cycles": None}
    if args.cycles == "accurate":
        if args.target != "fv1-asic-core":
            raise ValueError("cycle model requires fv1-asic-core")
        from v1_timed import TimedBus, report, run
        bus, commits = TimedBus(profile), []
        _, halt = run(words, bus, base=manifest["entry"], max_steps=args.max_steps,
                      retire=lambda _, commit: commits.append(commit))
        timing = report(bus, header["package_sha256"])
    else:
        from core import run
        bus = WordBus(profile)
        commits, halt = run(words, bus, base=manifest["entry"], max_steps=args.max_steps)
    result = {**header, "type": "halt", "seq": len(commits), "halt": list(halt),
              "output": bus.output, "retirements": len(commits),
              "dma_transactions": bus.events, "accelerator_transactions": bus.accelerator_events,
              "timing": timing}

    def records():
        yield header
        for index, (pc, word, rd, value, written) in enumerate(commits):
            yield {"type": "commit", "seq": index, "pc": pc, "insn": word,
                   "rd": rd, "value": value, "write": bool(written)}
        yield {key: result[key] for key in ("type", "seq", "halt", "output",
                                           "dma_transactions", "accelerator_transactions")}

    if args.action == "replay":
        with args.trace.open("rb") as stream:
            def input_records():
                while chunk := stream.readline((1 << 20) + 1):
                    if len(chunk) > (1 << 20):
                        raise ValueError("oversized trace record")
                    yield read_json(chunk)
            for index, (expected, observed) in enumerate(zip_longest(records(), input_records())):
                if json.dumps(expected, sort_keys=True) != json.dumps(observed, sort_keys=True):
                    raise ValueError(f"first trace difference at record {index}: {expected} != {observed}")
        result["replay_verified"] = True
    elif args.trace:
        with args.trace.open("x", encoding="ascii", newline="\n") as stream:
            for record in records():
                stream.write(json.dumps(record, sort_keys=True) + "\n")
    return result, int(halt[0] not in (8, 9))


def run_debug(args):
    use("fault-debug", "fault-sim", "fault-sdk")
    from firmware import MAX_PACKAGE, inspect, read_bounded
    from session import code_listing, code_symbols, execute

    profile, lock = load_profile(args.target)
    raw = read_bounded(args.package, MAX_PACKAGE)
    manifest, rom = inspect(raw, profile, lock)
    commands = read_json(read_bounded(args.commands, 64 * 1024))
    symbols = code_symbols(read_bounded(args.symbols, 256 * 1024).decode("utf-8")) if args.symbols else {}
    entry = manifest["entry"]
    listing = code_listing(read_bounded(args.listing, 512 * 1024).decode("utf-8"), rom, entry) if args.listing else {}
    return {"source": "faultsim", "target": profile["id"], "contract_sha256": lock["contract_sha256"],
            "package_sha256": sha(raw), "results": execute(rom, entry, profile, symbols, listing, commands)}


def main():
    parser = argparse.ArgumentParser(prog="fv")
    commands = parser.add_subparsers(dest="command", required=True)
    diagnostics = commands.add_parser("doctor")
    diagnostics.add_argument("--json", action="store_true")
    diagnostics.add_argument("--wsl", default=WSL)
    diagnostics.add_argument("--vivado")
    contract = commands.add_parser("contract").add_subparsers(dest="action", required=True)
    inspect = contract.add_parser("inspect")
    inspect.add_argument("--target", required=True)
    verify = contract.add_parser("verify")
    verify.add_argument("--hardware", type=Path)
    firmware = commands.add_parser("firmware").add_subparsers(dest="action", required=True)
    build = firmware.add_parser("build")
    build.add_argument("--target", required=True)
    build.add_argument("--source", type=Path, required=True)
    build.add_argument("--output-dir", type=Path, required=True)
    pack = firmware.add_parser("pack")
    pack.add_argument("--target", required=True)
    pack.add_argument("--elf", required=True, type=Path)
    pack.add_argument("--output", required=True, type=Path)
    inspect_firmware = firmware.add_parser("inspect")
    inspect_firmware.add_argument("package", type=Path)
    inspect_firmware.add_argument("--target", required=True)
    board = commands.add_parser("board").add_subparsers(dest="action", required=True)
    for action in ("capability", "prepare", "ingest"):
        command = board.add_parser(action)
        command.add_argument("--target", required=True)
        if action != "capability":
            command.add_argument("--bundle", type=Path, required=True)
        if action == "prepare":
            command.add_argument("--firmware", type=Path, required=True)
        if action == "ingest":
            command.add_argument("--manifest-sha256", required=True)
            command.add_argument("--receipt", type=Path, required=True)
            command.add_argument("--receipt-sha256", required=True)
            command.add_argument("--raw-log", type=Path, required=True)
    sim = commands.add_parser("sim").add_subparsers(dest="action", required=True)
    for action in ("run", "replay"):
        command = sim.add_parser(action)
        command.add_argument("package", type=Path)
        command.add_argument("--target", required=True)
        command.add_argument("--max-steps", type=int, default=4096)
        command.add_argument("--trace", type=Path, required=action == "replay")
        command.add_argument("--cycles", choices=("functional", "accurate"), default="functional",
                             help="v1 ASIC retirement timing, estimated outside the frozen O01 packages")
    nn = commands.add_parser("nn").add_subparsers(dest="action", required=True)
    select = nn.add_parser("select")
    select.add_argument("--target", required=True)
    select.add_argument("--operator", choices=("dot", "dense", "conv"), required=True)
    select.add_argument("--shape", nargs="+", type=int, required=True)
    select.add_argument("--evidence", type=Path)
    cc = commands.add_parser("cc").add_subparsers(dest="action", required=True)
    inspect_cc = cc.add_parser("inspect")
    inspect_cc.add_argument("model", type=Path)
    inspect_cc.add_argument("--target", required=True)
    inspect_cc.add_argument("--format", choices=("onnx", "native", "native-onnx"), default="onnx")
    lower_cc = cc.add_parser("lower")
    lower_cc.add_argument("model", type=Path)
    lower_cc.add_argument("--target", required=True)
    lower_cc.add_argument("--output", required=True, type=Path)
    lower_cc.add_argument("--format", choices=("onnx", "native", "native-onnx"), default="onnx")
    lower_cc.add_argument("--storage", choices=("sequential", "reuse"), default="reuse")
    lower_cc.add_argument("--stream-head", action="store_true",
                          help="consume native final-window frames incrementally in FC1")
    lower_cc.add_argument("--engine", action="store_true",
                          help="native C for the v1 DOT4 engine; build it with fault_nn_v1.c")
    lower_cc.add_argument("--keep-dead-nodes", action="store_true",
                          help="disable dead-node elimination for integer classifier ONNX graphs")
    lower_cc.add_argument("--fold-zero-bias", action="store_true",
                          help="eliminate internal integer additions whose constant bias is zero")
    lower_cc.add_argument("--enforce-target-memory", action="store_true",
                          help="reject native C whose minimum deployment memory exceeds the target")
    export_cc = cc.add_parser("export-onnx")
    export_cc.add_argument("model", type=Path)
    export_cc.add_argument("--output", type=Path, required=True)
    import_cc = cc.add_parser("import", help="trained ONNX network (floating point or QDQ) -> INT8 network and a report")
    import_cc.add_argument("model", type=Path)
    import_cc.add_argument("--data", type=Path, help=".npy windows, or .npz with x and, if known, the class numbers y; "
                           "sets the ranges of a floating-point network and measures the difference")
    import_cc.add_argument("--classes", help="names of the outputs, separated by commas")
    import_cc.add_argument("--output", type=Path, required=True, help="new file for the network, for fv v2 compile")
    compile_cc = cc.add_parser("compile")
    compile_cc.add_argument("model", type=Path)
    compile_cc.add_argument("--target", required=True)
    compile_cc.add_argument("--mode", choices=("full", "reuse", "certified", "joint", "adaptive"), required=True)
    compile_cc.add_argument("--input", required=True, type=Path)
    compile_cc.add_argument("--out", required=True, type=Path)
    compile_cc.add_argument("--backend", choices=("scalar", "packed", "engine"), default="scalar",
                            help="packed: DOT4 and RQNT8 instructions; engine: also the DOT4 streaming engine")
    for action, text in (("explain", "check a compiled network and print its manifest"),
                         ("run", "run a compiled network on its input in FaultSim: logits, class, cycles")):
        compiled = cc.add_parser(action, help=text)
        compiled.add_argument("package", type=Path)
        compiled.add_argument("--target", required=True)
    os_commands = commands.add_parser("os").add_subparsers(dest="action", required=True)
    for view in ("status", "tasks", "memory"):
        os_commands.add_parser(view).add_argument("receipt", type=Path)
    os_build = os_commands.add_parser("build")
    os_build.add_argument("--target", required=True)
    os_build.add_argument("--models", type=Path, required=True, help="model-fit receipt.json beside models.json")
    os_build.add_argument("--output-dir", type=Path, required=True)
    os_build.add_argument("--policy", choices=("round_robin", "priority_aging"), default="round_robin")
    os_build.add_argument("--mix", choices=("balanced", "speech_first", "bearing_first"), default="balanced")
    debug = commands.add_parser("debug").add_subparsers(dest="action", required=True)
    script = debug.add_parser("script")
    script.add_argument("package", type=Path)
    script.add_argument("commands", type=Path)
    script.add_argument("--target", required=True)
    script.add_argument("--symbols", type=Path)
    script.add_argument("--listing", type=Path)
    diff = debug.add_parser("diff")
    diff.add_argument("left", type=Path)
    diff.add_argument("right", type=Path)
    waveform = debug.add_parser("waveform")
    waveform.add_argument("trace", type=Path)
    waveform.add_argument("--signal", action="append", required=True)
    waveform.add_argument("--limit", type=int, default=512)
    waveform.add_argument("--end-fs", type=int)
    profiler = debug.add_parser("profile")
    profiler.add_argument("receipt", type=Path)
    board_profile = debug.add_parser("board-profile")
    board_profile.add_argument("receipt", type=Path)
    board_profile.add_argument("--receipt-sha256", required=True)
    board_profile_v2 = debug.add_parser("board-profile-v2", help="offline 2.0 board trace profile (no physical stepping)")
    board_profile_v2.add_argument("receipt", type=Path)
    board_profile_v2.add_argument("--receipt-sha256", required=True)
    board_profile_v2.add_argument("--rtl-evidence", type=Path, help="RTL NN evidence folder for side-by-side intervals")
    lab = commands.add_parser("lab").add_subparsers(dest="action", required=True)
    bench = lab.add_parser("bench")
    bench.add_argument("baseline", type=Path)
    bench.add_argument("candidate", type=Path)
    ppa = lab.add_parser("ppa")
    ppa.add_argument("--hardware", type=Path, required=True)
    release = lab.add_parser("release-check")
    release.add_argument("--target", required=True)
    release.add_argument("--spec", type=Path, required=True)
    release.add_argument("--explain", action="store_true", help="also say what each blocker needs and who it waits for")
    sweep = lab.add_parser("sweep")
    sweep.add_argument("--manifest", type=Path, required=True)
    sweep.add_argument("--vivado", type=Path)
    sweep.add_argument("--run", action="store_true")
    evidence = lab.add_parser("evidence").add_subparsers(dest="evidence_action", required=True)
    evidence_verify = evidence.add_parser("verify")
    evidence_verify.add_argument("--claims", type=Path, default=ROOT / "docs/research/CLAIMS.csv")
    staged = commands.add_parser("v2", help="2.0 target (fv2-pynq-k4_75; --allow-staged-target is needed only while a 2.0 target is not ACTIVE)")
    staged = staged.add_subparsers(dest="action", required=True)
    v2_build = staged.add_parser("build")
    v2_build.add_argument("sources", nargs="+", type=Path)
    v2_build.add_argument("--output-dir", required=True, type=Path)
    v2_sim = staged.add_parser("sim")
    v2_sim.add_argument("image_dir", type=Path)
    v2_sim.add_argument("--input", type=Path, help="hex words, one per line, for the stream input FIFO")
    v2_sim.add_argument("--max-steps", type=int, help="instruction limit (200000; a compiled model may use the maximum)")
    v2_compile = staged.add_parser("compile", help="ONNX/native model -> bound fv2c + fw2 images and load list")
    v2_compile.add_argument("model", type=Path)
    v2_compile.add_argument("--hop", required=True, type=int)
    v2_compile.add_argument("--variant", default="state")
    v2_compile.add_argument("--hops", type=int, default=16, help="stream length the host feed plan covers")
    v2_compile.add_argument("--output-dir", required=True, type=Path)
    v2_prove = staged.add_parser("prove", help="prove that a compiled image computes its model for every input stream")
    v2_prove.add_argument("image_dir", type=Path)
    v2_prove.add_argument("model", type=Path)
    v2_prove.add_argument("--hops", type=int, help="stream length (default: until every ring was filled from each place)")
    v2_prove.add_argument("--counterexample", type=Path, help="new file for the input words of a stream that goes wrong")
    v2_time = staged.add_parser("time", help="longest time of a compiled image for every input, however long it runs")
    v2_time.add_argument("image_dir", type=Path)
    v2_time.add_argument("model", type=Path)
    v2_time.add_argument("--sample-rate", type=float, metavar="HZ", help="samples per second of the sensor: does the image keep up?")
    v2_check = staged.add_parser("check", help="trained network -> does it fit, what changes, is it exact, is it in time")
    v2_check.add_argument("model", type=Path, help="ONNX file as exported from training")
    v2_check.add_argument("--data", required=True, type=Path, help="example windows, .npy or .npz (x and, if known, labels y)")
    v2_check.add_argument("--sample-rate", required=True, type=float, metavar="HZ", help="samples per second of the sensor")
    v2_check.add_argument("--classes", help="names of the classes, separated by commas")
    v2_check.add_argument("--hop", type=int, help="samples between two answers (default: about a quarter of the window)")
    v2_check.add_argument("--variant", choices=("state", "fast_gap"), help="firmware (default: the faster one for this network)")
    v2_check.add_argument("--output-dir", required=True, type=Path)
    v2_debug = staged.add_parser("debug")
    v2_debug.add_argument("image_dir", type=Path)
    v2_debug.add_argument("commands", type=Path)
    v2_debug.add_argument("--input", type=Path, help="hex words for the stream input FIFO")
    v2_prepare = staged.add_parser("board-prepare", help="board bundle (manifest, load list, input stream) for the device runner")
    v2_prepare.add_argument("image_dir", type=Path)
    v2_prepare.add_argument("--input", type=Path, help="hex words, one per line, for the stream input FIFO")
    v2_prepare.add_argument("--mode", choices=("halt", "stream"), required=True)
    v2_prepare.add_argument("--results", type=int, required=True, help="output words to collect per boot")
    v2_prepare.add_argument("--output-dir", required=True, type=Path)
    v2_ingest = staged.add_parser("board-ingest", help="check a returned board JSONL against its bundle and expected words")
    v2_ingest.add_argument("bundle_dir", type=Path)
    v2_ingest.add_argument("jsonl", type=Path)
    v2_ingest.add_argument("--expected", required=True, type=Path, help="hex words each boot must output (e.g. from fv v2 sim)")
    for command in (v2_build, v2_sim, v2_debug, v2_compile, v2_prove, v2_time, v2_check, v2_prepare, v2_ingest):
        command.add_argument("--target", required=True)
        command.add_argument("--allow-staged-target", action="store_true")
    args = parser.parse_args()
    code = 0
    try:
        if args.command == "v2":
            result, code = run_v2(args)
        elif args.command in ("firmware", "sim"):
            result, code = run_firmware(args)
        elif args.command == "board":
            use("fault-sdk")
            from transport import capabilities, ingest_rtl, write_bundle
            profile, lock = load_profile(args.target)
            if args.action == "capability":
                result = capabilities(profile)
            elif args.action == "prepare":
                result = write_bundle(args.bundle, args.firmware, profile, lock, sha)
            else:
                result = ingest_rtl(args.bundle, args.manifest_sha256, args.receipt, args.receipt_sha256,
                                    args.raw_log, profile, lock, sha, read_json)
        elif args.command == "debug":
            use("fault-debug")
            if args.action == "script":
                result = run_debug(args)
            elif args.action == "diff":
                spec = importlib.util.spec_from_file_location("fault_debug_trace", ROOT / "packages/fault-debug/trace.py")
                debugger = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(debugger)
                result = debugger.compare(args.left, args.right, read_json)
                code = int(not result["equal"])
            elif args.action == "waveform":
                from waveform import inspect
                result = inspect(args.trace, args.signal, args.limit, args.end_fs)
            elif args.action == "board-profile":
                from board_profile import summarize_k4
                result = summarize_k4(args.receipt, args.receipt_sha256)
            elif args.action == "board-profile-v2":
                from board_profile import summarize_v2
                result = summarize_v2(args.receipt, args.receipt_sha256,
                                      lambda target: staged_v2_target(target, False), args.rtl_evidence)
            else:
                from profiler import summarize
                result = summarize(args.receipt)
        elif args.command == "nn":
            use("fault-nn")
            from kernel_plan import select
            profile, lock = load_profile(args.target)
            receipt = read_json(args.evidence.read_bytes()) if args.evidence else None
            result = select(profile, lock, args.operator, args.shape, receipt)
        elif args.command == "cc" and args.action == "import":
            result = import_trained(args)
        elif args.command == "cc" and args.action == "export-onnx":
            import onnx
            use("fault-cc")
            from native import import_model
            from native_onnx import export_model
            ir = import_model(args.model)
            graph = export_model(ir)
            onnx.checker.check_model(graph, full_check=True)
            raw = graph.SerializeToString()
            with args.output.open("xb") as stream:
                stream.write(raw)
            result = {"model_sha256": ir["source_sha256"], "onnx_sha256": sha(raw), "nodes": len(graph.graph.node)}
        elif args.command == "cc" and args.action in ("compile", "explain", "run"):
            profile, lock = load_profile(args.target)
            use("fault-cc", "fault-sdk", "fault-nn", "fault-sim")
            from deploy import compile_model, explain, run_model
            if args.action != "compile":
                result = explain(args.package, profile, lock, read_json, sha)
                if args.action == "run":
                    result = run_model(args.package, result, profile, lock, sha)
            else:
                if args.mode != "full":
                    raise ValueError(f"unsupported compiler deployment mode for v1: {args.mode}")
                result = compile_model(ROOT, args.model, args.input, args.out, profile, lock, sha, args.backend)
                (args.out / "deployment.json").write_text(json.dumps(result, indent=2) + "\n",
                                                          encoding="utf-8", newline="\n")
        elif args.command == "cc":
            use("fault-cc")
            profile, lock = load_profile(args.target)
            compiler = importlib.import_module(
                {"onnx": "importer", "native": "native", "native-onnx": "native_onnx"}[args.format])
            result = {**compiler.import_model(args.model), "target": profile["id"],
                      "contract_sha256": lock["contract_sha256"]}
            if args.action == "lower":
                if profile["id"] != "fv1-asic-core":
                    raise ValueError("FaultCC lowering requires the v1 ASIC firmware target")
                if args.format in ("native", "native-onnx"):
                    if args.keep_dead_nodes or args.fold_zero_bias:
                        raise ValueError("classifier graph pass options require integer classifier ONNX lowering")
                    if args.storage != "reuse":
                        raise ValueError("native models require ring storage")
                    source, abi = compiler.lower(result, stream_head=args.stream_head, engine=args.engine)
                    capacity = {region["name"]: region["size"] for region in profile["memory_map"]}
                    abi["target_memory"] = compiler.check_target_memory(
                        abi, capacity["scratch"], capacity["DMEM"], strict=args.enforce_target_memory)
                else:
                    if args.stream_head or args.engine:
                        raise ValueError("--stream-head and --engine require native lowering")
                    if args.enforce_target_memory:
                        raise ValueError("--enforce-target-memory requires native lowering")
                    from lower_c import lower
                    source, abi = lower(result, args.storage, eliminate_dead=not args.keep_dead_nodes,
                                        fold_zeros=args.fold_zero_bias)
                encoded = source.encode("ascii")
                with args.output.open("xb") as stream:
                    stream.write(encoded)
                result.update(lowered_c_sha256=sha(encoded), lowering=abi)
        elif args.command == "lab":
            use("fault-lab")
            if args.action == "bench":
                from bench import compare
                paths = (args.baseline, args.candidate)
                reports = [read_json(path.read_bytes()) for path in paths]
                result = compare(reports[0], paths[0], reports[1], paths[1])
                code = int(result["status"] == "INCOMPARABLE")
            elif args.action == "ppa":
                from ppa import read_reports, verify
                result = verify(read_reports(args.hardware))
            elif args.action == "release-check":
                from release_check import preflight
                result = preflight(ROOT, args.spec, args.target, sha, read_json, explained=args.explain)
                code = int(result["status"] != "RELEASE_CANDIDATE")
            elif args.action == "evidence":
                from evidence_index import verify_claims
                result = verify_claims(ROOT, args.claims, sha, read_json)
            else:
                from sweep import run_sweep
                result = run_sweep(ROOT, read_json(args.manifest.read_bytes()), args.vivado, args.run, sha, read_json)
                code = result.get("exit", 0)
        elif args.command == "os" and args.action == "build":
            use("fault-os")
            from build_app import build_inference
            profile, lock = load_profile(args.target)
            result = build_inference(ROOT, args.models, args.output_dir, profile, lock, sha, args.policy, args.mix)
        elif args.command == "os":
            use("fault-os")
            from monitor import inspect
            receipt = read_json(args.receipt.read_bytes())
            profile, lock = load_profile("fv1-asic-core")
            if (not isinstance(receipt, dict) or receipt.get("hardware_commit") != profile["hardware_commit"]
                    or receipt.get("contract_sha256") != lock["contract_sha256"]):
                raise ValueError("FaultOS receipt does not match the pinned v1 target")
            result = inspect(receipt, args.action)
        elif args.command == "doctor":
            result = doctor(args.wsl, args.vivado)
        elif args.action == "inspect" and args.target in TARGETS:
            result, _ = load_profile(args.target)
        elif args.action == "inspect":
            entry, manifest = staged_v2_target(args.target, allow=True)
            result = {**manifest, "target_status": entry["status"], "contract_sha256": entry["contract_sha256"]}
        else:
            result = {}
            for target in sorted(TARGETS):
                profile, lock = load_profile(target)
                result[target] = {"profile_valid": True, "sha256": lock["contract_sha256"],
                                  "verified_source_files": verify_sources(profile, lock, args.hardware)
                                  if args.hardware else None}
            result["v2_targets"] = verify_v2_targets(args.hardware)
        print(json.dumps(result, indent=2, ensure_ascii=True))
        return code
    except (KeyError, IndexError, TypeError, AttributeError, StopIteration, OverflowError, RecursionError) as exc:
        place = traceback.extract_tb(exc.__traceback__)[-1]
        parser.exit(1, f"an input file does not have the expected structure: {exc!r} "
                       f"({Path(place.filename).name}:{place.lineno})\n")
    except (ValueError, OSError, ImportError, subprocess.SubprocessError) as exc:
        parser.exit(1, f"{exc}\n")


if __name__ == "__main__":
    sys.exit(main())
