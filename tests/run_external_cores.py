"""Pinned external core compile/elaboration and RV32IM execution doctor."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import sys
from uuid import uuid4

from run_rtl import ROOT, execute, hardware_blob, sha

# x1=17, x2=5, x3=signature base. Store MUL, DIV and REM results.
WORDS = [0x01100093, 0x00500113, 0x100001b7, 0x02208233, 0x0041a023,
         0x0220c233, 0x0041a223, 0x0220e233, 0x0041a423, 0x0000006f]
SIGNATURE = [(0x10000000, 85), (0x10000004, 3), (0x10000008, 2)]
PICO = "ef203c2b0a3fb793280f5114941416c425c5b461"
CV = "360d272898d81806be3377193870dbf83a3ea79f"


def materialize(name, baseline, commit, url, path, caches):
    path.mkdir()
    cache = caches / name
    license_file = "COPYING" if name == "picorv32" else "LICENSE"
    result = {"baseline": baseline, "commit": commit, "source": url, "exit": 1}
    license_data = hardware_blob(cache, commit, license_file)
    (path / license_file).write_bytes(license_data)
    result["license_sha256"] = sha(license_data)
    sources = []
    include = []
    if baseline == "B4":
        sources = ["picorv32.v"]
        result["config"] = {"ENABLE_MUL": 1, "ENABLE_DIV": 1, "ENABLE_IRQ": 0, "COMPRESSED_ISA": 0}
    else:
        name_of_manifest = "cv32e40p_manifest.flist"
        manifest = hardware_blob(cache, commit, name_of_manifest)
        (path / name_of_manifest).write_bytes(manifest)
        result["upstream_manifest_sha256"] = sha(manifest)
        for line in manifest.decode().splitlines():
            line = line.strip()
            if not line.startswith("${DESIGN_RTL_DIR}/"):
                continue
            relative = line.removeprefix("${DESIGN_RTL_DIR}/")
            if relative.startswith("../"):
                if relative.endswith("/cv32e40p_sim_clock_gate.sv"):
                    sources.append(relative[3:])
            else:
                sources.append("rtl/" + relative)
        include = ["-i", "rtl/include"]
        result["config"] = {"COREV_PULP": 1, "COREV_CLUSTER": 0, "FPU": 0, "ZFINX": 0}
    result["rtl_sha256"] = {}
    for key in sources:
        raw = hardware_blob(cache, commit, key)
        target = path / key
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(raw)
        result["rtl_sha256"][key] = sha(raw)
    if not sources:
        raise ValueError("no upstream sources")
    return result, sources, include


def probe(name, baseline, commit, url, path, caches, tool):
    bench = ROOT / "tests/rtl/tb_external_cores.sv"
    result = {"baseline": baseline, "commit": commit, "source": url, "exit": 1}
    try:
        result, sources, include = materialize(name, baseline, commit, url, path, caches)
        (path / bench.name).write_bytes(bench.read_bytes())
        (path / "rv32im.mem").write_text("".join(f"{word:08x}\n" for word in WORDS + [0] * (256 - len(WORDS))), encoding="ascii")
        execute([tool("xvlog"), "--sv", *include, *sources, bench.name], path, "xvlog")
        execute([tool("xelab"), f"tb_{name}", "-s", name, "--mt", "off", "--timescale", "1ns/1ps"], path, "xelab")
        observed = execute([tool("xsim"), name, "-runall"], path, "xsim")
        signature = [tuple(int(x, 16) for x in match) for match in
                     re.findall(r"^FV_SIGNATURE ([0-9a-fA-F]+) ([0-9a-fA-F]+)", observed, re.MULTILINE)]
        if signature != SIGNATURE or "Fatal:" in observed:
            raise ValueError(f"RV32IM signature mismatch: {signature}")
        result.update(exit=0, signature=signature)
    except (RuntimeError, ValueError, OSError) as exc:
        result["error"] = str(exc)
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--cache", type=Path, default=ROOT/".tooling/cores")
    parser.add_argument("--vivado", type=Path, required=True)
    args = parser.parse_args()
    run_id = datetime.now(timezone.utc).strftime("k1-external-%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    folder = ROOT / "evidence" / run_id
    folder.mkdir()
    def tool(name):
        return str(args.vivado.resolve() / (f"{name}.bat" if sys.platform == "win32" else name))

    items = [("picorv32", "B4", PICO, "https://github.com/YosysHQ/picorv32"),
             ("cv32e40p", "B5", CV, "https://github.com/openhwfoundation/cv32e40p")]
    results = [probe(*item, folder / item[0], args.cache, tool) for item in items]
    result = {"run_id": run_id, "exit": int(any(x["exit"] for x in results)), "evidence_level": "SIM",
              "boundary": "External RTL doctor, standard MUL/DIV/REM signature. No benchmark timing.",
              "results": results, "script_sha256": sha(Path(__file__).read_bytes()),
              "testbench_sha256": sha((ROOT/"tests/rtl/tb_external_cores.sv").read_bytes()),
              "files_sha256": {p.relative_to(folder).as_posix(): sha(p.read_bytes()) for p in folder.glob("*/*")
                              if p.is_file() and (p.suffix in {".stdout", ".stderr", ".json", ".mem", ".flist"}
                                                 or p.name in {"LICENSE", "COPYING"})}}
    (folder / "receipt.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"run_id": run_id, "exit": result["exit"], "results": [
        {k: v for k, v in item.items() if k != "rtl_sha256"} for item in results]}, indent=2))
    return result["exit"]


if __name__ == "__main__":
    sys.exit(main())
