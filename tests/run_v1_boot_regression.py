"""Re-run the frozen ASIC UART regression with fresh RTL and fixtures."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
from uuid import uuid4

from run_rtl import ROOT, execute, hardware_blob, load_profile, sha


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--hardware", type=Path, required=True)
    parser.add_argument("--vivado", type=Path, required=True)
    args = parser.parse_args()
    profile, lock = load_profile("fv1-asic-core")
    run_id = datetime.now(timezone.utc).strftime("k2-boot-%Y%m%dT%H%M%SZ-")+uuid4().hex[:8]
    directory = ROOT/"evidence"/run_id
    directory.mkdir()
    work = directory/"rtl"
    work.mkdir()
    rom = directory/"programs"
    rom.mkdir()
    receipt = {"run_id":run_id,"exit":1,"hardware_commit":profile["hardware_commit"],
               "contract_sha256":lock["contract_sha256"],"evidence_level":"SIM",
               "boundary":"Frozen UART regression through ASIC SoC; original accelerated UART and timeout parameters"}
    try:
        prefix = "final/design/"
        rtl = sorted(key for key in lock["source_sha256"] if key.startswith(prefix+"rtl/"))
        keys = [*rtl, *(prefix+name for name in ("macros/model.v","verify/tb_asic_boot.sv","programs/stream_demo.mem"))]
        receipt["source_sha256"] = {}
        for key in keys:
            raw = hardware_blob(args.hardware,profile["hardware_commit"],key)
            digest = sha(raw)
            if key in lock["source_sha256"] and digest != lock["source_sha256"][key]:
                raise ValueError(f"incorrect source identity for {key}")
            receipt["source_sha256"][key] = digest
            (work if not key.endswith(".mem") else rom).joinpath(Path(key).name).write_bytes(raw)
        def tool(name):
            return str(args.vivado.resolve()/(f"{name}.bat" if sys.platform=="win32" else name))
        libs = ["fault_v_pkg.sv","a_stream_pkg.sv"]
        units = [Path(key).name for key in rtl if Path(key).name not in libs]
        execute([tool("xvlog"),"--sv",*libs,*units,"model.v","tb_asic_boot.sv"],work,"xvlog")
        execute([tool("xelab"),"tb_asic_boot","-s","boot","--mt","off"],work,"xelab")
        out = execute([tool("xsim"),"boot","-runall"],work,"xsim")
        if "ALL ASIC UART BOOT TESTS PASSED" not in out or "Fatal:" in out:
            raise ValueError("missing positive and negative UART acceptance marker")
        receipt.update(exit=0, validations=["zero size","oversize","CRC","timeout","frame error","reset",
                                            "short zero fill","full program reload","maximum image"])
    except (ValueError,OSError,RuntimeError) as exc:
        receipt["error"] = str(exc)
    receipt["files_sha256"] = {p.relative_to(directory).as_posix():sha(p.read_bytes())
                                for p in [*work.glob("*"),*rom.glob("*")]
                                if p.is_file() and p.suffix in (".stdout",".stderr",".json",".mem")}
    (directory/"receipt.json").write_text(json.dumps(receipt,indent=2)+"\n")
    print(json.dumps({k:v for k,v in receipt.items() if k not in {"files_sha256","source_sha256"}},indent=2))
    return receipt["exit"]


if __name__=="__main__":
    sys.exit(main())
