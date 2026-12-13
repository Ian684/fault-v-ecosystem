"""Source audit for optional rows O02 (preemption) and O03 (physical debug) on the pinned RTL.

Reads every RTL file of the pinned v1 core (final/design/rtl at the fv1-asic-core pin) and of the 2.0 board build (the
.sv/.v bitstream sources of the locked fv2-pynq-k4_75 manifest) through git objects, records their blob hashes and
every line that mentions a capability term (interrupt, trap CSR, MRET/WFI, timer, debug request, single step,
trigger/watchpoint, JTAG/DMI). A human reading of those lines decides each capability; the receipt keeps the raw
hits so the decision can be re-checked. Usage: python -B tests/audit_optional_capabilities.py --hardware PATH
"""
import argparse
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess

ROOT = Path(__file__).resolve().parents[1]
V1_PIN = "78ac5dafed39086dcfbdd36641ed08dff7d4b1d8"
TERMS = {
    "interrupt": r"\b(irq|interrupt|meip|mtip|msip|mie|mip)\b",
    "trap_csr": r"\b(csr\w*|mtvec|mepc|mcause|mstatus|mscratch|mtval)\b",
    "trap_return": r"\b(mret|wfi|sret|dret)\b",
    "timer": r"\b(mtime\w*|timer\w*|mtimecmp)\b",
    "debug_request": r"\b(debug_req\w*|halt_req\w*|haltreq|resumereq|dcsr|dpc|dmi\w*|jtag\w*|tck|tms|tdi|tdo)\b",
    "single_step": r"\b(step\w*|single_step)\b",
    "trigger": r"\b(trigger\w*|tdata\d|watchpoint\w*|breakpoint\w*)\b",
}
# 32-bit SYSTEM encodings the decoder would need for trap return / CSR access.
ENCODINGS = {"mret": "30200073", "wfi": "10500073"}


def git(hardware, *args):
    return subprocess.run(["git", "-C", str(hardware), *args], check=True, capture_output=True).stdout


def audit(hardware, commit, paths):
    files, hits = {}, {term: [] for term in TERMS}
    for path in paths:
        raw = git(hardware, "show", f"{commit}:{path}")
        files[path] = sha256(raw).hexdigest()
        text = raw.decode("utf-8", "replace")
        for number, line in enumerate(text.splitlines(), 1):
            code = line.split("//", 1)[0]
            for term, pattern in TERMS.items():
                if re.search(pattern, code, re.I):
                    hits[term].append(f"{path}:{number}: {line.strip()[:160]}")
        for name, word in ENCODINGS.items():
            if re.search(word, text, re.I):
                hits["trap_return"].append(f"{path}: encoding {name} 0x{word}")
    return {"commit": commit, "files": files, "hits": hits}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--hardware", type=Path, required=True)
    args = cli.parse_args()
    run_id = datetime.now(timezone.utc).strftime("k9-optional-capabilities-%Y%m%dT%H%M%SZ")
    out = ROOT / "evidence" / run_id
    out.mkdir()
    v1 = [p for p in git(args.hardware, "ls-tree", "-r", "--name-only", V1_PIN, "final/design/rtl").decode().split()
          if p.endswith((".sv", ".v"))]
    lock = json.loads((ROOT / "contracts/target.lock.json").read_bytes())
    entry = next(t for t in lock["v2_targets"] if t["id"] == "fv2-pynq-k4_75")
    manifest = json.loads((ROOT / "contracts" / entry["manifest"]).read_bytes())
    v2 = [p for p in manifest["bitstream_sources"] if p.endswith((".sv", ".v"))]
    report = {"run_id": run_id, "evidence_level": "SOURCE_AUDIT", "rows": ["O02", "O03"],
              "fv1-asic-core": audit(args.hardware, V1_PIN, v1),
              "fv2-pynq-k4_75": audit(args.hardware, entry["hardware_commit"], v2)}
    for target in ("fv1-asic-core", "fv2-pynq-k4_75"):
        for path, digest in report[target]["files"].items():
            if target == "fv2-pynq-k4_75" and manifest["bitstream_sources"][path]["git_blob_sha256"] != digest:
                raise ValueError(f"{path}: differs from the locked manifest")
    report["counts"] = {t: {k: len(v) for k, v in report[t]["hits"].items()} for t in ("fv1-asic-core", "fv2-pynq-k4_75")}
    (out / "receipt.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(run_id, json.dumps(report["counts"]))


if __name__ == "__main__":
    main()
