"""Build and independently check the SDK CPU slice against pinned ASIC RTL."""

import argparse
from datetime import datetime, timezone
import importlib.util
import json
from pathlib import Path
import sys
from uuid import uuid4

from run_rtl import ROOT, execute, run_target, sha


def module_at(name, source):
    spec = importlib.util.spec_from_file_location(name, source)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def main():
    cli = argparse.ArgumentParser()
    cli.add_argument("--hardware", required=True, type=Path)
    cli.add_argument("--vivado", required=True, type=Path)
    cli.add_argument("--gcc-prefix", required=True)
    args = cli.parse_args()
    run_id = datetime.now(timezone.utc).strftime("k1-sdk-%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    directory = ROOT / "evidence" / run_id
    directory.mkdir()
    sdk = ROOT / "packages/fault-sdk/build_smoke.py"
    sim = ROOT / "packages/fault-sim/core.py"
    result = {"run_id": run_id, "exit": 1, "expected_a0": 54, "boundary": "compiled C to CPU RTL"}
    try:
        words = module_at("fault_sdk_smoke", sdk).build(ROOT, directory, execute, args.gcc_prefix)
        trace, halt = module_at("fault_sim_core", sim).run(words)
        values = [value for _, _, rd, value, written in trace if rd == 10 and written]
        if values[-1:] != [result["expected_a0"]] or halt != (9, 12, 0):
            raise AssertionError({"last_a0": values[-1:], "halt": halt})
        result.update(run_target("fv1-asic-core", args, directory/"fv1-asic-core", words, trace, halt))
        result["observed_a0"] = values[-1]
        result["expected_trace"] = trace
    except Exception as error:
        result["error"] = str(error)
    result["files_sha256"] = {p.relative_to(directory).as_posix(): sha(p.read_bytes()) for
                              p in directory.rglob("*") if p.is_file() and
                              p.suffix in {".elf", ".bin", ".stdout", ".stderr", ".json", ".map", ".mem", ".c", ".S", ".ld"}}
    result["software_sha256"] = {p.relative_to(ROOT).as_posix(): sha(p.read_bytes()) for
                                p in (sdk,sim,Path(__file__).resolve(),ROOT/"tests/run_rtl.py",
                                      ROOT/"tests/rtl/tb_cpu_smoke.sv",ROOT/"fv.py")}
    (directory / "receipt.json").write_text(json.dumps(result, indent=2)+"\n",encoding="utf-8")
    print(json.dumps({k:v for k,v in result.items() if k not in {"files_sha256", "software_sha256", "rtl_sha256","expected_trace"}},indent=2))
    return result["exit"]


if __name__ == "__main__":
    sys.exit(main())
