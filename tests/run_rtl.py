"""Compare a hand-checkable program against independent Python and both pinned RTL CPUs."""
import argparse
from datetime import datetime, timezone
import importlib.util
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import time
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fv import ROOT, TARGETS, hardware_blob, load_profile, sha

PROGRAM = [
    0x00500093,  # addi x1, x0, 5
    0xffd00113,  # addi x2, x0, -3
    0x002081b3,  # add x3, x1, x2
    0x40218233,  # sub x4, x3, x2
    0x0020828b,  # dot4 x5, x1, x2
    0x0220828b,  # dot4acc x5, x1, x2 (old x5)
    0x06300013,  # addi x0, x0, 99
    0x00000313,  # addi x6, x0, 0
    0x00100073,  # ebreak
]
# x2 bytes are fd ff ff ff. DOT4 = 5*(-3) + 0*(-1) + 0*(-1) + 0*(-1).
GOLDEN = [(4*i, word, rd, value, int(bool(rd))) for i, (word, rd, value) in enumerate(
    zip(PROGRAM, (1, 2, 3, 4, 5, 5, 0, 6), (5, 0xfffffffd, 2, 5, 0xfffffff1, 0xffffffe2, 0, 0)))]
HALT = (9, 32, 0)
UNITS = ("fault_v_pkg", "alu", "branch_compare", "control_fsm", "custom_exec", "decoder",
         "fault_v_cpu", "imm_gen", "load_extract", "pc_reg", "regfile", "store_align")


def execute(argv, path, name, *, timeout=120, process_tree=False):
    start = time.monotonic()
    try:
        if process_tree:
            stdout, stderr, code = run_tree(argv, path, timeout)
        else:
            result = subprocess.run(argv, cwd=path, capture_output=True, timeout=timeout, check=False)
            stdout, stderr, code = result.stdout, result.stderr, result.returncode
    except subprocess.TimeoutExpired as error:
        stdout, stderr, code = error.stdout or b"", (error.stderr or b"") + b"\nTIMEOUT\n", None
    except OSError as error:
        stdout, stderr, code = b"", str(error).encode(), None
    (path / f"{name}.stdout").write_bytes(stdout)
    (path / f"{name}.stderr").write_bytes(stderr)
    (path / f"{name}.json").write_text(json.dumps({
        "command": argv, "exit": code, "elapsed_seconds": time.monotonic() - start}, indent=2))
    if code != 0:
        raise RuntimeError(f"{name} exited {code}. See {path}")
    return stdout.decode(errors="replace")


def run_tree(argv, path, timeout):
    options = {"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {"start_new_session": True}
    with subprocess.Popen(argv, cwd=path, stdout=subprocess.PIPE, stderr=subprocess.PIPE, **options) as proc:
        try:
            stdout, stderr = proc.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            if os.name == "nt":
                launcher = Path(os.environ["SystemRoot"]) / "System32/taskkill.exe"
                result = subprocess.run([str(launcher), "/PID", str(proc.pid), "/T", "/F"],
                                        creationflags=subprocess.CREATE_NO_WINDOW, capture_output=True, timeout=5)
                if result.returncode != 0 and proc.poll() is None:
                    proc.kill()
            else:
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
            stdout, stderr = proc.communicate(timeout=5)
            raise subprocess.TimeoutExpired(argv, timeout, output=stdout, stderr=stderr)
        return stdout, stderr, proc.returncode


def run_target(target, args, path, program=PROGRAM, expected=GOLDEN, halt=HALT):
    path.mkdir()
    profile, lock = load_profile(target)
    prefix = "final/design/rtl/" if target == "fv1-asic-core" else "demo/fault-v-cnn-demo-v1.0/cnn_build/rtl/"
    for unit in UNITS:
        name = f"{unit}.sv"
        source = prefix + name
        data = hardware_blob(args.hardware, profile["hardware_commit"], source)
        if sha(data) != lock["source_sha256"][source]:
            raise ValueError(f"RTL hash mismatch: {source}")
        (path / name).write_bytes(data)
    bench = path / "tb_cpu_smoke.sv"
    bench.write_bytes((ROOT / "tests" / "rtl" / bench.name).read_bytes())
    image = path / "smoke.mem"
    image.write_text("".join(f"{word:08x}\n" for word in program + [0] * (256 - len(program))))
    tool = lambda name: str(args.vivado.resolve() / (f"{name}.bat" if sys.platform == "win32" else name))
    execute([tool("xvlog"), "--sv", *(f"{unit}.sv" for unit in UNITS), bench.name], path, "xvlog")
    execute([tool("xelab"), "tb_cpu_smoke", "-s", "smoke"], path, "xelab")
    output = execute([tool("xsim"), "smoke", "-runall"], path, "xsim")
    trace = [tuple(int(field, 16) for field in line.split()[1:]) for line in output.splitlines()
             if line.startswith("FV_COMMIT ")]
    stops = [tuple(int(field, 16) for field in line.split()[1:]) for line in output.splitlines()
             if line.startswith("FV_HALT ")]
    if trace != expected or stops != [halt]:
        raise AssertionError({"expected": [expected, halt], "actual": [trace, stops]})
    return {"target": target, "exit": 0, "hardware_commit": profile["hardware_commit"],
            "contract_sha256": lock["contract_sha256"], "firmware_sha256": sha(image.read_bytes()),
            "retirements": len(trace), "halt": stops[0], "boundary": "CPU instruction commit",
            "evidence_level": "SIM", "rtl_sha256": {prefix+f"{unit}.sv":
            lock["source_sha256"][prefix+f"{unit}.sv"] for unit in UNITS}}


def main():
    cli = argparse.ArgumentParser()
    cli.add_argument("--hardware", required=True, type=Path)
    cli.add_argument("--vivado", required=True, type=Path)
    args = cli.parse_args()
    run_id = datetime.now(timezone.utc).strftime("k0-rtl-%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    run_dir = ROOT / "evidence" / run_id
    run_dir.mkdir(parents=True)
    source = ROOT / "packages" / "fault-sim" / "core.py"
    spec = importlib.util.spec_from_file_location("fault_sim_core", source)
    simulator = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(simulator)
    actual = simulator.run(PROGRAM)
    if actual != (GOLDEN, HALT):
        raise AssertionError({"expected": (GOLDEN, HALT), "actual": actual})
    results = []
    for target in sorted(TARGETS):
        path = run_dir / target
        try:
            results.append(run_target(target, args, path))
        except (RuntimeError, ValueError, OSError, AssertionError, subprocess.SubprocessError) as error:
            results.append({"target": target, "exit": 1, "error": str(error)})
    inputs = (source, Path(__file__), ROOT / "tests/rtl/tb_cpu_smoke.sv", ROOT / "fv.py")
    result = {"run_id": run_id, "inputs_sha256": {p.relative_to(ROOT).as_posix(): sha(p.read_bytes()) for p in inputs},
              "golden": GOLDEN, "expected_halt": HALT, "results": results,
              "logs_sha256": {p.relative_to(run_dir).as_posix(): sha(p.read_bytes())
                              for p in sorted(run_dir.glob("*/*")) if p.is_file() and
                              p.suffix in {".stdout", ".stderr", ".json"}}}
    (run_dir / "receipt.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"run_id": run_id, "results": results}, indent=2))
    return any(item["exit"] for item in results)


if __name__ == "__main__":
    sys.exit(main())
