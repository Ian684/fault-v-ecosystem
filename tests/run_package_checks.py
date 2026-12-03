"""Repack and deterministically replay the ten validated SDK firmware images."""
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import sys
from uuid import uuid4

from run_rtl import ROOT, execute, sha

SOURCES = (
    ("c-smoke", "k1-sdk-20261203T090307Z-e206cfe6/smoke.elf", None),
    ("soc-dma", "k1-soc-20261203T101653Z-44a77565/firmware.elf", 68),
    *((name, f"k2-sdk-20261203T104708Z-03c1f3bd/{name}/example.elf", char)
      for name, char in (("gpio", 71), ("uart", 85), ("byte-lanes", 77), ("loop-sum", 76),
                         ("packed-dot8", 56), ("scratch-copy", 83))),
    ("stream-dot4", "k2-sdk-20261203T104835Z-37ec1013/stream-dot4/example.elf", 65),
    ("fence", "k2-sdk-20261203T104906Z-e78f54ed/fence/example.elf", 70),
)


def main():
    root = ROOT/"evidence"
    run_id = datetime.now(timezone.utc).strftime("k2-replay-%Y%m%dT%H%M%SZ-")+uuid4().hex[:8]
    work = root/run_id
    work.mkdir()
    cli = [sys.executable, "-B", str(ROOT/"fv.py")]
    target = ["--target", "fv1-asic-core"]
    checked = []
    code = 0
    error = None
    try:
        for name, source, expected in SOURCES:
            output = work/name
            output.mkdir()
            elf = root/source
            package = output/"example.fvp"
            packed = json.loads(execute([*cli, "firmware","pack",*target,"--elf",str(elf),"--output",str(package)],output,"pack"))
            trace_path = output/"example.jsonl"
            options = [str(package),*target,"--trace",str(trace_path)]
            sim = json.loads(execute([*cli,"sim","run",*options],output,"sim"))
            replay = json.loads(execute([*cli,"sim","replay",*options],output,"replay"))
            records = [json.loads(line) for line in trace_path.read_text().splitlines()]
            if sim["halt"][0] != 9 or sim["output"].get("uart_data") != expected or not replay["replay_verified"]:
                raise ValueError(f"unexpected trace output for {name}")
            timing = {"model": "functional", "cycles": None}
            if sim["timing"] != timing or replay["timing"] != timing:
                raise ValueError(f"functional simulator returned a cycle estimate for {name}")
            if name == "c-smoke":
                values = [r["value"] for r in records if r["type"] == "commit" and r["rd"] == 10]
                if values[-1:] != [54]:
                    raise ValueError("unexpected C return value")
            checked.append({"name":name,"source_elf":source,"source_sha256":sha(elf.read_bytes()),
                            "package_sha256":packed["package_sha256"],"rom_sha256":packed["rom_sha256"],
                            "trace_sha256":sha(trace_path.read_bytes()),"retirements":sim["retirements"],
                            "timing":timing})
        proc = subprocess.run([sys.executable,"-B","-m","unittest","discover","-s","tests","-v"],
                              cwd=ROOT,capture_output=True,timeout=60)
        (work/"tests.stdout").write_bytes(proc.stdout)
        (work/"tests.stderr").write_bytes(proc.stderr)
        if proc.returncode:
            raise ValueError("host tests failed")
        if len({r["rom_sha256"] for r in checked}) != len(SOURCES):
            raise ValueError("replay suite repeated a firmware image")
    except (OSError, RuntimeError, ValueError, KeyError) as exc:
        code, error = 1, str(exc)
    paths = ("fv.py", "packages/fault-sdk/firmware.py", "packages/fault-sim/core.py",
             "packages/fault-sim/custom.py", "packages/fault-sim/soc.py", "packages/fault-sim/bus.py",
             "tests/run_package_checks.py", "tests/test_firmware.py", "tests/test_sim_state.py")
    receipt = {"run_id":run_id,"exit":code,"error":error,"replays":checked,
               "software_sha256":{p:sha((ROOT/p).read_bytes()) for p in paths},
               "files_sha256":{p.relative_to(work).as_posix():sha(p.read_bytes())
                               for p in work.rglob("*") if p.is_file()}}
    (work/"receipt.json").write_text(json.dumps(receipt,indent=2)+"\n")
    print(json.dumps({"run_id":run_id,"exit":code,"replays":len(checked),"error":error},indent=2))
    return code


if __name__=="__main__":
    sys.exit(main())
