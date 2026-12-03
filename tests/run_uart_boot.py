"""Verify the compiled C program's real framing against the ASIC loader RTL."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
from uuid import uuid4

from run_rtl import ROOT, execute, hardware_blob, load_profile, sha
from run_sdk_smoke import module_at


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--hardware",type=Path,required=True)
    parser.add_argument("--vivado",type=Path,required=True)
    parser.add_argument("--build-run",type=Path,required=True)
    args=parser.parse_args()
    profile,lock=load_profile("fv1-asic-core")
    firmware=(args.build_run/"firmware.bin").read_bytes()
    build=json.loads((args.build_run/"receipt.json").read_bytes())
    if (build["exit"]!=0 or build["contract_sha256"]!=lock["contract_sha256"]
            or build["files_sha256"]["firmware.bin"]!=sha(firmware)):
        raise ValueError("wrong firmware or contract identity for UART test")
    boot_file=ROOT/"packages/fault-sdk/uart_boot.py"
    boot=module_at("uart_boot",boot_file)
    packet=boot.encode_packet(firmware,profile)
    run_id=datetime.now(timezone.utc).strftime("k1-uart-%Y%m%dT%H%M%SZ-")+uuid4().hex[:8]
    work=ROOT/"evidence"/run_id
    work.mkdir()
    inputs=[boot_file,Path(__file__).resolve(),ROOT/"tests/rtl/tb_uart_boot.sv"]
    (work/"packet.hex").write_text("".join(f"{byte:02x}\n" for byte in packet),encoding="ascii")
    (work/"packet_size.txt").write_text(f"{len(packet)}\n",encoding="ascii")
    expected=firmware.ljust(16384,b"\0")
    (work/"expected.hex").write_text("".join(f"{int.from_bytes(expected[i:i+4],'little'):08x}\n"
                                            for i in range(0,16384,4)),encoding="ascii")
    (work/inputs[-1].name).write_bytes(inputs[-1].read_bytes())
    sources=["fault_v_uart_rx.sv","fault_v_loader.sv"]
    source_hashes={}
    for name in sources:
        source=f"final/design/rtl/{name}"
        content=hardware_blob(args.hardware,profile["hardware_commit"],source)
        if sha(content)!=lock["source_sha256"][source]:
            raise ValueError(f"RTL identity mismatch: {source}")
        source_hashes[source]=sha(content)
        (work/name).write_bytes(content)
    tool=lambda name:str(args.vivado.resolve()/(f"{name}.bat" if sys.platform=="win32" else name))
    result={"run_id":run_id,"target":profile["id"],"hardware_commit":profile["hardware_commit"],
            "contract_sha256":lock["contract_sha256"],"source_sha256":source_hashes,"exit":1,
            "firmware_sha256":sha(firmware),"packet_sha256":sha(packet),"packet_bytes":len(packet),
            "build_run_id":build["run_id"],"evidence_level":"SIM","boundary":"UART to IMEM writes"}
    try:
        execute([tool("xvlog"),"--sv",*sources,inputs[-1].name],work,"xvlog")
        execute([tool("xelab"),"tb_uart_boot","-s","uart"],work,"xelab")
        out=execute([tool("xsim"),"uart","-runall"],work,"xsim")
        if "FV_CRC_REJECTED" not in out or "FV_BOOT_WORDS 4096" not in out or "Fatal:" in out:
            raise ValueError("UART loader did not pass all independent checks")
        result.update(exit=0,crc_rejected=True,imem_words_verified=4096)
    except (OSError,RuntimeError,ValueError) as exc:
        result["error"]=str(exc)
    result["software_sha256"]={p.relative_to(ROOT).as_posix():sha(p.read_bytes()) for p in inputs}
    result["files_sha256"]={p.name:sha(p.read_bytes()) for p in work.iterdir()
                            if p.is_file() and p.suffix in {".stdout",".stderr",".json",".hex",".txt"}}
    (work/"receipt.json").write_text(json.dumps(result,indent=2)+"\n",encoding="utf-8")
    print(json.dumps({k:v for k,v in result.items() if k not in {"files_sha256","software_sha256"}},indent=2))
    return result["exit"]


if __name__=="__main__":
    sys.exit(main())
