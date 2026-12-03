"""Build, package, execute and replay six freestanding Fault-V SDK examples."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
from uuid import uuid4

from run_rtl import ROOT, execute, load_profile, sha
from run_sdk_smoke import module_at
from run_soc_dma import run_rtl

EXAMPLES = {"gpio": (71, 5), "uart": (85, 0), "byte-lanes": (77, 0), "loop-sum": (76, 0),
            "packed-dot8": (56, 0), "scratch-copy": (83, 0), "stream-dot4": (65, 0), "fence": (70, 0)}
RTL = {"gpio", "byte-lanes", "packed-dot8", "scratch-copy", "stream-dot4"}


def simulate(folder, image, char, gpio, max_steps=4096):
    cli = [sys.executable, "-B", str(ROOT/"fv.py"), "sim"]
    options = [str(image.resolve()), "--target", "fv1-asic-core", "--max-steps", str(max_steps),
               "--trace", str((folder/"example.jsonl").resolve())]
    got = json.loads(execute([*cli, "run", *options], folder, "simulate"))
    replay = json.loads(execute([*cli, "replay", *options], folder, "replay"))
    if (got["halt"][0] != 9 or got["output"].get("program_status") != 1
            or got["output"].get("uart_data") != char or got["output"].get("gpio_out", 0) != gpio
            or replay.get("replay_verified") is not True):
        raise ValueError(f"bad SDK example output: {got}")
    return got


def build(args, name, folder, profile, lock):
    for item in (name+".S", "common.inc", "fail.inc"):
        (folder/item).write_bytes((ROOT/"examples/isa-tour"/item).read_bytes())
    (folder/"asic.ld").write_bytes((ROOT/"examples/soc-dma/asic.ld").read_bytes())
    command = []
    if sys.platform == "win32":
        directory = execute(["wsl", "-d", "Ubuntu-D", "--", "wslpath", "-a", folder.as_posix()],
                            folder, "wslpath").strip()
        command = ["wsl", "-d", "Ubuntu-D", "--cd", directory, "--"]
    execute([*command, args.gcc_prefix+"-gcc", "-march=rv32i", "-mabi=ilp32", "-mno-relax",
             "-nostdlib", "-Wl,-T,asic.ld,--no-relax,-Map=example.map", name+".S", "-o", "example.elf"],
            folder, "gcc")
    execute([*command, args.gcc_prefix+"-objdump", "-d", "example.elf"], folder, "objdump")
    sdk = module_at("sdk_package", ROOT/"packages/fault-sdk/firmware.py")
    raw = sdk.pack((folder/"example.elf").read_bytes(), profile, lock)
    image = folder/"example.fvp"
    image.write_bytes(raw)
    _, rom = sdk.inspect(raw, profile, lock)
    return image, rom


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--hardware", type=Path, required=True)
    parser.add_argument("--vivado", type=Path, required=True)
    parser.add_argument("--gcc-prefix", required=True)
    parser.add_argument("--only", choices=EXAMPLES, action="append")
    args = parser.parse_args()
    profile, lock = load_profile("fv1-asic-core")
    uart = module_at("sdk_uart", ROOT/"packages/fault-sdk/uart_boot.py")
    run_id = datetime.now(timezone.utc).strftime("k2-sdk-%Y%m%dT%H%M%SZ-")+uuid4().hex[:8]
    folder = ROOT/"evidence"/run_id
    folder.mkdir()
    results = []
    for name in args.only or EXAMPLES:
        char, gpio = EXAMPLES[name]
        work = folder/name
        work.mkdir()
        result = {"example": name, "exit": 1, "rtl_requested": name in RTL}
        try:
            image, rom = build(args, name, work, profile, lock)
            sim = simulate(work, image, char, gpio)
            result.update(package_sha256=sha(image.read_bytes()), rom_sha256=sha(rom), sim=sim)
            if name in RTL:
                expected = {"halt": sim["halt"], "output": {**sim["output"], "gpio_out": gpio},
                            "dma": [], "stack_writes": []}
                if name == "stream-dot4":
                    reference = [[kind, addr] if kind == "read" else [kind, addr, value]
                                 for kind, addr, value in sim["accelerator_transactions"]]
                    golden = [["read", 0x10000000], ["read", 0x10000008], ["read", 0x10000004],
                              ["read", 0x1000000c], ["write", 0x10010000, 0xfffffffb]]
                    if reference != golden:
                        raise ValueError("functional accelerator transactions disagree with golden")
                    expected["accelerator"] = reference
                run_rtl(args, work, profile, lock, uart.encode_packet(rom, profile), [expected, expected], result)
            result["exit"] = 0
        except (ValueError, OSError, KeyError, RuntimeError) as exc:
            result["error"] = str(exc)
        results.append(result)
    tracked = {".stdout",".stderr",".elf",".json",".jsonl",".fvp",".map",".hex",".txt",".inc",".S",".ld"}
    paths = [*folder.glob("*/*"), *folder.glob("*/rtl/*")]
    receipt = {"run_id":run_id,"hardware_commit":profile["hardware_commit"],
               "contract_sha256":lock["contract_sha256"],
               "exit":int(any(r["exit"] for r in results)),"results":results,
               "files_sha256":{p.relative_to(folder).as_posix():sha(p.read_bytes())
                               for p in paths if p.is_file() and p.suffix in tracked}}
    (folder/"receipt.json").write_text(json.dumps(receipt,indent=2)+"\n")
    print(json.dumps({"run_id":run_id,"exit":receipt["exit"],"results":[
        {k:v for k,v in r.items() if k not in {"rtl_sha256","rtl_observations"}} for r in results]},indent=2))
    return receipt["exit"]


if __name__=="__main__":
    sys.exit(main())
