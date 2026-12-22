"""Build one local C application using the pinned Fault-V ASIC SDK."""
import json
from pathlib import Path
import subprocess

from build_soc import build
from firmware import MAX_ELF, inspect, pack, read_bounded


def compile_command(argv, work, name):
    try:
        result = subprocess.run(argv, cwd=work, capture_output=True, timeout=90)
    except subprocess.TimeoutExpired as exc:
        (work / f"{name}.stdout").write_bytes(exc.stdout or b"")
        (work / f"{name}.stderr").write_bytes((exc.stderr or b"") + b"\nTIMEOUT\n")
        (work / f"{name}.json").write_text(json.dumps({"command": argv, "exit": None}), encoding="utf-8")
        raise
    (work / f"{name}.stdout").write_bytes(result.stdout)
    (work / f"{name}.stderr").write_bytes(result.stderr)
    (work / f"{name}.json").write_text(json.dumps({"command": argv, "exit": result.returncode}), encoding="utf-8")
    if result.returncode:
        raw = result.stderr or result.stdout      # wsl.exe writes its own errors to stdout, in UTF-16
        text = raw.decode("utf-16le" if b"\0" in raw[:100] else "utf-8", errors="replace").strip()
        raise ValueError(f"{name} failed; see {work / (name + '.stderr')}\n{text[-2000:]}")
    return result.stdout.decode("utf-8", errors="replace")


def build_local(root, source, work, profile, lock, sha):
    if profile["id"] != "fv1-asic-core":
        raise ValueError("the current C SDK requires the v1 ASIC target")
    if source.suffix.lower() != ".c":
        raise ValueError("the application entry point must be a C file")
    raw = read_bounded(source, 256 * 1024)
    work = work.resolve()
    try:
        work.mkdir()
    except FileExistsError as exc:
        raise ValueError(f"output directory already exists: {work}") from exc
    # Snapshot the caller's source before starting the multi-pass toolchain.
    input_path = work / "application.c"
    input_path.write_bytes(raw)
    sdk = root / "packages/fault-sdk"
    includes = tuple(sdk / name for name in ("fault_v_isa.h", "fault_v_job.h"))
    # GCC otherwise gives assembly objects random names that enter the linked ELF symbols.
    payload, symbols = build(root, work, compile_command, "riscv64-unknown-elf", profile,
                             application=input_path, extra_sources=includes, compiler_runtime=True,
                             cflags=("-save-temps=obj",))
    package = pack(read_bounded(work / "firmware.elf", MAX_ELF), profile, lock)
    manifest, packaged = inspect(package, profile, lock)
    if payload != packaged:
        raise ValueError("linked IMEM and firmware package differ")
    (work / "firmware.fvp").write_bytes(package)
    return {"target": profile["id"], "hardware_commit": profile["hardware_commit"],
            "contract_sha256": lock["contract_sha256"], "source_sha256": sha(raw), "package_sha256": sha(package),
            "rom_sha256": sha(payload), "entry": manifest["entry"], "symbols": symbols,
            "files_sha256": {p.name: sha(p.read_bytes()) for p in work.iterdir() if p.is_file()}}
