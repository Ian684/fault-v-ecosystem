"""Audit the committed G3 RVFI proof scope and the accompanying G4 simulation."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path, PurePosixPath
import re
import sys
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from fv import ROOT, hardware_blob, sha

COMMIT = "7df80bbfef9c479bd633a5d7c765559ef9a9c103"
RVFI = "v2/evidence/g3/rvfi"
EQUIV = "v2/evidence/g3/rvfi_equiv"
MUL_TIMEOUTS = {f"insn_{instruction}_ch0" for instruction in ("mul", "mulh", "mulhsu", "mulhu")}


def audit(hardware):
    digests = {}

    def read(path):
        raw = hardware_blob(hardware, COMMIT, path)
        digests[path] = sha(raw)
        return raw.decode("utf-8").replace("\r\n", "\n")

    def manifest(directory):
        entries = {}
        for line in read(directory + "/SHA256SUMS").splitlines():
            expected, name = line.split(" *", 1)
            path = PurePosixPath(name)
            if path.is_absolute() or ".." in path.parts or str(path) in entries:
                raise ValueError(f"invalid manifest path: {name}")
            source = f"{directory}/{path}"
            entries[str(path)] = read(source)
            if digests[source] != expected:
                raise ValueError(f"manifest digest disagrees with committed blob: {source}")
        return entries

    rvfi = manifest(RVFI)
    equivalence = manifest(EQUIV)
    metadata = json.loads(rvfi["meta.json"])
    checks = rvfi["checks.cfg"]
    for requirement in ("isa rv32im", "solver bmc3", "- cover", "- insn_(div|divu|rem|remu)_ch0"):
        if requirement not in checks:
            raise ValueError(f"RVFI configuration missing {requirement}")
    bounded, timeouts = {}, {}
    for record in rvfi["results_main.txt"].splitlines():
        name, result, elapsed, *_ = record.split()
        config = rvfi[f"logs/{name}.sby"]
        log = rvfi[f"logs/{name}.log"]
        if name == "cover":
            if result != "exit=1" or "Invalid engine 'abc' for cover mode" not in log:
                raise ValueError("unexpected RVFI cover configuration")
            continue
        depth = int(re.search(r"(?m)^depth (\d+)$", config)[1])
        expected_depth = 25 if name.startswith("insn_") else 33
        if depth != expected_depth or "mode bmc" not in config or "abc bmc3" not in config:
            raise ValueError(f"unexpected BMC configuration: {name}")
        if result == "exit=0" and "DONE (PASS, rc=0)" in log and f"No output asserted in {depth} frames" in log:
            bounded[name] = depth
        elif result == "exit=124" and "external termination signal" in log and "DONE (" not in log:
            timeouts[name] = int(elapsed.removeprefix("secs="))
        else:
            raise ValueError(f"unclassified BMC outcome: {name}")
    if len(bounded) != 42 or len(bounded) != metadata["result"]["pass"] or set(timeouts) != MUL_TIMEOUTS:
        raise ValueError("unexpected set of bounded results and timeouts")

    reach = {}
    harness = rvfi["reach.sv"]
    for index, instruction in re.findall(r"(?m)^\s*(\d+):\s*hit = .*?//\s*(\w+)", harness):
        name = f"reach_{index}"
        config = rvfi[f"reach/{name}.sby"]
        log = rvfi[f"reach/{name}.log"]
        frame = re.search(r"was asserted in frame (\d+)", log)
        if (f"chparam -set K {index} reach" not in config or "depth 24" not in config
                or not frame or not 0 <= int(frame[1]) < 24
                or "returned FAIL" not in log or "DONE (ERROR, rc=16)" not in log
                or "yices-smt2' not found" not in log):
            raise ValueError(f"unexpected reachability outcome: {instruction}")
        reach[instruction] = int(frame[1])
    if len(reach) != 21 or min(reach.values()) != 7 or max(reach.values()) != 14:
        raise ValueError("unexpected reachability coverage")

    mutants = {}
    for name in ("fv2_mut_alu_insn_add_ch0", "fv2_mut_alu_insn_addi_ch0", "fv2_mut_pc8_insn_add_ch0",
                 "fv2_mut_pc8_pc_fwd_ch0"):
        log = rvfi[f"mutants/{name}.log"]
        if name.endswith("pc_fwd_ch0") and "DONE (PASS, rc=0)" in log:
            mutants[name] = "PASS_SELF_CONSISTENT"
        elif "returned FAIL" in log and "DONE (ERROR, rc=16)" in log and "yices-smt2' not found" in log:
            mutants[name] = "ENGINE_COUNTEREXAMPLE_WITHOUT_SMT_REPLAY"
        else:
            raise ValueError(f"unexpected RVFI mutation outcome: {name}")

    cpu_path = "v2/rtl/v1_zmmul_p/fault_v_cpu.sv"
    read(cpu_path)
    equiv_metadata = json.loads(equivalence["meta.json"])
    if (digests[cpu_path] != equiv_metadata["source_rtl_sha256"]
            or "5094 are proven and 0 are unproven" not in equivalence["equiv_check.log"]
            or "Equivalence successfully proven!" not in equivalence["equiv_check.log"]
            or "ERROR: Found 60 unproven $equiv cells" not in equivalence["equiv_check_mut.log"]):
        raise ValueError("tap equivalence or negative control disagrees")

    isa = "v2/evidence/g4/isa/isa_diff_"
    sim = json.loads(read(isa + "zmmul_p.json"))
    sim_mutant = json.loads(read(isa + "mut_mulh_sb.json"))
    if (sim["verdict"] != "PASS" or sim["mismatches"] != 0 or sim["first_mismatch"] is not None
            or sim["mul_retired"] != 1226 or sim_mutant["mismatches"] != 2 or not sim_mutant["first_mismatch"]):
        raise ValueError("G4 simulation outcome or negative control disagrees")
    return {
        "exit": 0, "source_commit": COMMIT, "evidence_level": "ARCHIVE_AUDIT",
        "scope": "Committed G3 proof and G4 differential simulation records, audited without rerunning the engines",
        "bounded_checks_by_sby_frames": bounded, "inconclusive_timeout_elapsed_seconds": timeouts,
        "reachability_engine_frames_without_smt_replay": reach, "rvfi_mutant_outcomes": mutants,
        "tap_equivalence": {"cells_proven": 5094, "pc_mutant_unproven_cells": 60},
        "zmmul_differential_simulation": sim, "zmmul_simulation_mutant_mismatches": sim_mutant["mismatches"],
        "source_recorded_dirty": {"rvfi": metadata["dirty"], "equivalence": equiv_metadata["dirty"]},
        "upstream_files_sha256": digests,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--hardware", required=True, type=Path)
    args = parser.parse_args()
    result = audit(args.hardware)
    run_id = datetime.now(timezone.utc).strftime("k5-g3-rvfi-audit-%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    output = ROOT / "evidence" / run_id
    output.mkdir()
    result["run_id"] = run_id
    (output / "receipt.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(run_id)


if __name__ == "__main__":
    main()
