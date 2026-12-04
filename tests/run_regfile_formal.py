"""Bounded exhaustive read/write/reset properties for the pinned v1 regfile."""
import argparse
from datetime import datetime, timezone
import difflib
import json
from pathlib import Path
import subprocess
import sys
from uuid import uuid4

from run_rtl import ROOT, hardware_blob, load_profile, sha

DEPTH = 5
SOURCE = "final/design/rtl/regfile.sv"


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--hardware", type=Path, required=True)
    cli.add_argument("--wsl", default="Ubuntu-D")
    args = cli.parse_args()
    run_id = datetime.now(timezone.utc).strftime("k5-regfile-formal-%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    evidence, work = (ROOT / path / run_id for path in ("evidence", ".tooling"))
    evidence.mkdir()
    work.mkdir(parents=True)
    profile, lock = load_profile("fv1-asic-core")
    original = hardware_blob(args.hardware, profile["hardware_commit"], SOURCE)
    digest = sha(original)
    if digest != lock["source_sha256"][SOURCE]:
        raise ValueError("regfile does not match the hardware contract")
    sources = {"regfile.sv": original,
               "regfile_properties.sv": (ROOT / "tests/rtl/regfile_properties.sv").read_bytes()}
    for name, raw in sources.items():
        (work / name).write_bytes(raw)
        (evidence / name).write_bytes(raw)
    text = original.decode("utf-8")
    old = "(rs1_addr == 5'd0) ? 32'b0"
    if text.count(old) != 1:
        raise ValueError("x0 mutation is ambiguous")
    changed = text.replace(old, "(rs1_addr == 5'd0) ? 32'b1", 1)
    (work / "mutant.sv").write_bytes(changed.encode("utf-8"))
    patch = difflib.unified_diff(text.splitlines(True), changed.splitlines(True), "regfile.sv", "mutant.sv")
    (evidence / "zero-read.patch").write_text("".join(patch), encoding="utf-8", newline="\n")
    command = ["yosys"]
    if sys.platform == "win32":
        wsl = ["wsl", "-d", args.wsl, "--"]
        mapped = subprocess.check_output([*wsl, "wslpath", "-a", work.as_posix()], timeout=15).decode().strip()
        command = ["wsl", "-d", args.wsl, "--cd", mapped, "--", *command]
    standard = f"sat -seq {DEPTH} -timeout 30 -set-at 1 rst 1"
    prove = standard + " -prove-skip 1 -prove ok 1 -show-ports"
    cases = {f"bounded-port{swap + 1}-x{register}": ("regfile.sv", register, swap, prove + " -verify", b"SUCCESS!")
             for register in (1, 7, 31) for swap in (0, 1)}
    cases["non-vacuity"] = ("regfile.sv", 7, 0, standard + " -set-at 2 rst 0 -set-at 2 rd_we 1"
                           " -set-at 2 rd_addr 7 -set-at 2 rd_data 42 -set-at 3 nonzero_read 1 -show-ports",
                           b"SAT solving finished - model found:")
    cases["mutated-zero"] = ("mutant.sv", 7, 0, prove + " -falsify", b"FAIL!")
    checks = {}
    for label, (rtl, register, swap, check, marker) in cases.items():
        script = (f"read_verilog -formal -sv {rtl} regfile_properties.sv; "
                  f"chparam -set WATCHED {register} -set SWAP {swap} regfile_properties; "
                  f"prep -top regfile_properties -flatten; memory_map; opt; {check}")
        argv = [*command, "-p", script]
        proc = subprocess.run(argv, cwd=work, timeout=45, capture_output=True)
        (evidence / f"{label}.stdout").write_bytes(proc.stdout)
        (evidence / f"{label}.stderr").write_bytes(proc.stderr)
        checks[label] = {"command": argv, "exit": proc.returncode, "observed": proc.returncode == 0 and marker in proc.stdout}
    status = int(not all(check["observed"] for check in checks.values()))
    receipt = {"run_id": run_id, "exit": status, "hardware_commit": profile["hardware_commit"],
               "contract_sha256": lock["contract_sha256"], "rtl_sha256": digest, "depth": DEPTH,
               "evidence_level": "FORMAL_BOUNDED", "initial_condition": "Two-state SAT; rst high at step 1; assertions from step 2",
               "scope": "Synchronous reset and arbitrary write traces; observations at x0 and x1/x7/x31 on both ports",
               "checks": checks, "files_sha256": {path.name: sha(path.read_bytes()) for path in evidence.iterdir()}}
    (evidence / "receipt.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(run_id)
    return status


if __name__ == "__main__":
    raise SystemExit(main())
