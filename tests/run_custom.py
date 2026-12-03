"""Seeded independent custom-instruction differential on both frozen RTL variants."""

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import random
import re
import sys
from uuid import uuid4

from run_rtl import ROOT, TARGETS, execute, hardware_blob, load_profile, sha
from run_sdk_smoke import module_at

SEED = 0xf417
EDGES = (0, 1, 3, 0x7fffffff, 0x80000000, 0xffffffff, 0x80808080, 0x7f7f7f7f,
         0x80008000, 0x00010001, 0x0001ffff)


def main():
    cli = argparse.ArgumentParser()
    cli.add_argument("--hardware", required=True, type=Path)
    cli.add_argument("--vivado", required=True, type=Path)
    args = cli.parse_args()
    run_id = datetime.now(timezone.utc).strftime("v1-custom-%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    folder = ROOT / "evidence" / run_id
    folder.mkdir()
    oracle_src = ROOT / "packages/fault-sim/custom.py"
    oracle = module_at("custom_number_model", oracle_src)
    bench = ROOT / "tests/rtl/tb_custom.sv"
    outcomes = []
    for target in sorted(TARGETS):
        profile, lock = load_profile(target)
        directory = folder / target
        directory.mkdir()
        shutil_bytes = bench.read_bytes()
        (directory / bench.name).write_bytes(shutil_bytes)
        paths = [p for p in lock["source_sha256"] if p.endswith(("/fault_v_pkg.sv","/custom_exec.sv"))]
        names = []
        for path in sorted(paths, reverse=True):
            data = hardware_blob(args.hardware, profile["hardware_commit"], path)
            if sha(data) != lock["source_sha256"][path]:
                raise ValueError(f"incorrect RTL identity: {path}")
            name = Path(path).name
            (directory/name).write_bytes(data)
            names.append(name)
        vectors = []
        randomizer = random.Random(SEED)
        per_op = {}
        for code, instruction in enumerate(profile["isa"]["custom"]):
            name = instruction["name"]
            inputs = [(a,b,EDGES[(i+j)%len(EDGES)]) for i,a in enumerate(EDGES)
                      for j,b in enumerate(EDGES)]
            if name == "RQNT8":
                inputs.extend((a, 0x00010001, 0) for a in (1,3,0xffffffff,0xfffffffd))
            inputs.extend(tuple(randomizer.getrandbits(32) for _ in range(3)) for _ in range(850))
            per_op[name] = len(inputs)
            for a,b,old in inputs:
                value = oracle.execute_custom(name,a,b,old)
                vectors.append(f"{code} {a:08x} {b:08x} {old:08x} {value:08x}")
        (directory/"vectors.txt").write_text("\n".join(vectors)+"\n",encoding="ascii",newline="")
        result = {"target":target,"hardware_commit":profile["hardware_commit"],
                  "contract_sha256":lock["contract_sha256"],"per_op":per_op,
                  "vector_sha256":sha((directory/"vectors.txt").read_bytes()),
                  "rtl_sha256":{path:lock["source_sha256"][path] for path in paths},"exit":1}
        tool = lambda name: str(args.vivado.resolve()/(f"{name}.bat" if sys.platform=="win32" else name))
        try:
            execute([tool("xvlog"),"--sv",*names,bench.name],directory,"xvlog")
            execute([tool("xelab"),"tb_custom","-s","custom"],directory,"xelab")
            stdout=execute([tool("xsim"),"custom","-runall"],directory,"xsim")
            if re.findall(r"^FV_CUSTOM_MATCHED (\d+)\s*$",stdout,re.MULTILINE)!=[str(len(vectors))]:
                raise ValueError("XSim did not report all expected comparisons")
            result.update(exit=0, comparisons=len(vectors))
        except (OSError,RuntimeError,ValueError) as error:
            result["error"]=str(error)
        outcomes.append(result)
    inputs=(Path(__file__).resolve(),oracle_src,bench,ROOT/"packages/fault-sim/core.py")
    receipt={"run_id":run_id,"seed":SEED,"evidence_level":"SIM","boundary":"custom execution unit",
             "software_sha256":{p.relative_to(ROOT).as_posix():sha(p.read_bytes()) for p in inputs},
             "results":outcomes,"logs_sha256":{p.relative_to(folder).as_posix():sha(p.read_bytes())
             for p in folder.glob("*/*") if p.is_file() and p.suffix in (".stdout",".stderr",".json",".txt")}}
    (folder/"receipt.json").write_text(json.dumps(receipt,indent=2)+"\n",encoding="utf-8")
    print(json.dumps({"run_id":run_id,"results":outcomes},indent=2))
    return any(r["exit"] for r in outcomes)


if __name__=="__main__":
    sys.exit(main())
