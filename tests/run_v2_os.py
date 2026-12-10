"""FaultOS on the 2.0 target: the unchanged cooperative runtime and its v1 test firmware, built by the 2.0 SDK.

`packages/fault-os/fault_os.c` and `examples/cooperative-runtime/{main,negative}.c` are compiled for rv32i_zmmul
with a 2.0 `mmio.h` that maps the progress markers (GPIO_OUT, UART_DATA) to the declared stream output word,
because the 2.0 memory map has no GPIO or UART for user firmware. Each build runs in FaultSim (Zmmul, 2.0 bus)
and on the 2.0 RTL from the manifest's bitstream sources through the board AXI loader, two boots. Expected
markers and status come from the test sources themselves (1, 2, 7, 'O' / 7, 'N'; main returns 1). The job HAL
(`fault_os_job.c`) drives the v1 DMA/DOT4 engines, which the 2.0 SoC does not expose: it is rejected here.
"""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import sys
from uuid import uuid4

from run_rtl import ROOT, execute, hardware_blob, sha
from run_v2_sdk import RTL_ORDER, RTL_TAIL, bench

sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "packages/fault-sdk"))
sys.path.insert(0, str(ROOT / "packages/fault-sim"))
from fv import CONTRACTS, read_json, verify_v2_targets  # noqa: E402
import build_v2  # noqa: E402
from core import run  # noqa: E402
from soc_v2 import V2Bus  # noqa: E402

CASES = {"round_robin": ("main.c", "ROUND_ROBIN", [1, 2, 7, ord("O")]),
         "priority_aging": ("main.c", "PRIORITY_AGING", [1, 2, 7, ord("O")]),
         "directed_negative": ("negative.c", "ROUND_ROBIN", [7, ord("N")])}


def mmio(manifest):
    out = int(manifest["abi"]["memory_map"]["stream_io"][0], 16) + 8
    return ("#ifndef FV2_OS_MMIO_H\n#define FV2_OS_MMIO_H\n#include <stdint.h>\n"
            "#define REG32(a) (*(volatile uint32_t *)(uintptr_t)(a))\n"
            f"#define GPIO_OUT 0x{out:08x}u\n#define UART_DATA 0x{out:08x}u\n#endif\n")


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--hardware", required=True, type=Path)
    cli.add_argument("--wsl", default="Ubuntu-D")
    args = cli.parse_args()
    run_id = datetime.now(timezone.utc).strftime("k7-v2-os-%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    evidence, scratch = ROOT / "evidence" / run_id, ROOT / ".tooling" / run_id
    evidence.mkdir()
    scratch.mkdir()
    report = {"run_id": run_id, "exit": 1, "evidence_level": "SIM", "target": "fv2-pynq-k4_75", "cases": {}}
    try:
        status = verify_v2_targets(args.hardware)["fv2-pynq-k4_75"]
        entry = next(item for item in read_json((CONTRACTS / "target.lock.json").read_bytes())["v2_targets"]
                     if item["id"] == "fv2-pynq-k4_75")
        manifest = read_json((CONTRACTS / entry["manifest"]).read_bytes())
        report.update(hardware_commit=entry["hardware_commit"], contract_sha256=entry["contract_sha256"],
                      target_status=status["status"])
        wsl = ["wsl", "-d", args.wsl]

        def linux_for(path):
            return [*wsl, "--cd", execute([*wsl, "--", "wslpath", "-a", path.as_posix()], path, "wslpath").strip(),
                    "--"]

        rtl = scratch / "rtl"
        rtl.mkdir()
        paths = [name for name in manifest["bitstream_sources"] if name.endswith((".sv", ".v"))]
        if paths[:2] != RTL_ORDER or not set(RTL_TAIL) <= set(paths):
            raise ValueError("manifest bitstream sources lack the expected 2.0 SoC files")
        for name in paths:
            raw = hardware_blob(args.hardware, entry["hardware_commit"], name)
            if sha(raw) != manifest["bitstream_sources"][name]["git_blob_sha256"]:
                raise ValueError(f"RTL source not bound by the manifest: {name}")
            if name.endswith("/fv2_soc.sv"):
                raw = raw.replace(b"sin_valid = 1'b0", b"sin_valid").replace(b"sin_data = 32'd0", b"sin_data")
            (rtl / Path(name).name).write_bytes(raw)
        tb = hardware_blob(args.hardware, entry["hardware_commit"], "v2/verify/board/tb_board.sv").decode("ascii")
        package, examples = ROOT / "packages/fault-os", ROOT / "examples/cooperative-runtime"
        report["sources_sha256"] = {path.name: sha(path.read_bytes()) for path in
                                    (package / "fault_os.c", package / "fault_os.h", examples / "main.c",
                                     examples / "negative.c")}
        failures = []
        for case, (source, policy, markers) in CASES.items():
            work = scratch / case
            work.mkdir()
            for path in (package / "fault_os.c", package / "fault_os.h", examples / source):
                (work / path.name).write_bytes(path.read_bytes())
            (work / "mmio.h").write_text(mmio(manifest), encoding="ascii", newline="\n")
            linux = linux_for(work)
            image, imem, dmem, loads = build_v2.build(work, [source, "fault_os.c"], execute, manifest, entry,
                                                      cflags=[f"-DFV_OS_TEST_POLICY=FV_OS_{policy}"], linux=linux)
            bus = V2Bus(manifest, [])
            bus.load(image["dmem_base"], dmem)
            commits, halt = run(imem, bus, base=image["entry"], max_steps=2_000_000, extensions={"zmmul"})
            sim = {"halt": list(halt), "program_status": bus.program_status, "retired": len(commits),
                   "markers": bus.output}
            # One unread input word keeps the bench arrays non-empty; FaultOS never reads the stream.
            (work / "load_addr.hex").write_text("".join(f"{a:08x}\n" for a, _ in loads), encoding="ascii")
            (work / "load_word.hex").write_text("".join(f"{w:08x}\n" for _, w in loads), encoding="ascii")
            (work / "stream.hex").write_text("00000000\n", encoding="ascii")
            for name in paths:
                (work / Path(name).name).write_bytes((rtl / Path(name).name).read_bytes())
            # The runtime retires ~0.4 M instructions; the shared bench's 400 k status polls are too few.
            text = bench(tb, loads, [0], markers, manifest).replace("poll < 400000", "poll < 20000000")
            (work / "tb_board.sv").write_text(text.replace("#4s;", "#40s;"), encoding="ascii")
            (work / "top.sv").write_text("module top; tb_board #(.CPU_REQ_REG(1),.CPU_REQ_DEC(1)) t(); endmodule\n",
                                         encoding="ascii")
            execute([*linux, "verilator", "--binary", "--timing", "-Wno-fatal", "-j", "4", "--top-module", "top",
                     *(Path(name).name for name in paths), "tb_board.sv", "top.sv"], work, "verilator-build",
                    timeout=900)
            output = execute([*linux, "./obj_dir/Vtop"], work, "verilator-run", timeout=1200)
            boots = []
            for boot in range(2):
                line = re.search(rf"^V2_BOOT {boot} ([0-9a-f]+) ([0-9a-f]+)\r?$", output, re.MULTILINE)
                outs = [int(m.group(1), 16) for m in
                        re.finditer(rf"^V2_OUT {boot} \d+ \d+ ([0-9a-f]+)\r?$", output, re.MULTILINE)]
                word = int(line.group(1), 16) if line else 0
                boots.append({"status": line.group(1) if line else None,
                              "program_status": line.group(2) if line else None, "markers": outs,
                              "halt_cause": (word >> 16) & 255, "halted": bool(word & 1)})
            ok = (sim["halt"][0] == 9 and sim["program_status"] == 1 and sim["markers"] == markers
                  and "V2_DONE" in output
                  and all(b["halted"] and b["halt_cause"] == 9 and b["program_status"] == "00000001"
                          and b["markers"] == markers for b in boots))
            report["cases"][case] = {"source": source, "policy": policy, "expected_markers": markers,
                                     "image": image, "faultsim": sim, "rtl_boots": boots,
                                     "verdict": "PASS" if ok else "FAIL"}
            if not ok:
                failures.append(case)
        job = scratch / "job_hal"
        job.mkdir()
        for path in (package / "fault_os_job.c", package / "fault_os_job.h", package / "fault_os.c",
                     package / "fault_os.h", ROOT / "packages/fault-sdk/fault_v_job.h", examples / "jobs.c"):
            (job / path.name).write_bytes(path.read_bytes())
        (job / "mmio.h").write_text(mmio(manifest), encoding="ascii", newline="\n")
        try:
            build_v2.build(job, ["jobs.c", "fault_os_job.c", "fault_os.c"], execute, manifest, entry,
                           linux=linux_for(job))
            refused = None
        except (RuntimeError, ValueError) as error:
            refused = str(error)
        stderr = (job / "link.stderr").read_text(encoding="utf-8", errors="replace") if (job / "link.stderr").exists() else ""
        report["job_hal"] = {"build_refused": refused is not None,
                             "undeclared": sorted(set(re.findall(r"'(DMA_BASE|ACC_BASE)' undeclared", stderr))),
                             "decision": "REJECTED: the v1 DMA/DOT4 job HAL has no engines in the 2.0 user ABI"}
        if refused is None or not report["job_hal"]["undeclared"]:
            failures.append("job_hal_not_refused")
        if failures:
            raise ValueError(f"FaultOS cases failed on 2.0: {failures}")
        report["exit"] = 0
    except (OSError, RuntimeError, ValueError, KeyError, StopIteration) as error:
        report["error"] = str(error)
    for path in sorted(scratch.rglob("*")):
        if (path.is_file() and "obj_dir" not in path.parts and "rtl" not in path.parts
                and path.suffix in {".stdout", ".stderr", ".json", ".hex", ".c", ".h", ".ld", ".S", ".map", ".sv"}
                and not (path.suffix == ".sv" and path.name not in {"tb_board.sv", "top.sv"})):
            target = evidence / path.relative_to(scratch)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(path.read_bytes())
    report["files_sha256"] = {path.relative_to(evidence).as_posix(): sha(path.read_bytes())
                              for path in sorted(evidence.rglob("*")) if path.is_file()}
    (evidence / "receipt.json").write_text(json.dumps(report, indent=2) + "\n", encoding="ascii", newline="\n")
    print(json.dumps({key: report[key] for key in ("run_id", "exit", "error") if key in report}))
    return report["exit"]


if __name__ == "__main__":
    raise SystemExit(main())
