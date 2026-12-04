"""Measure which arithmetic implementation changes the directed probes detect."""
import difflib
from datetime import datetime, timezone
from hashlib import sha256
import json
import subprocess
import sys
from uuid import uuid4

from run_sdk_smoke import ROOT


# Expected words come from the v1 instruction semantics and hand-evaluated lanes.
# Only the selected mutant source is imported in each isolated subprocess.
CASES = (
    ("dot4_signed", "signed(b >> offset, 8)", "(b >> offset & 255)",
     "DOT4", [1, 0xFF, 0], 0xFFFFFFFF),
    ("mac16_accumulation", '(old_rd if name == "MAC16" else 0)', '0',
     "MAC16", [2, 3, 7], 13),
    ("add32_saturation", "limit(signed(a, 32) + signed(b, 32), 32)", "signed(a, 32) + signed(b, 32)",
     "ADDSAT", [0x7FFFFFFF, 1, 0], 0x7FFFFFFF),
    ("qnt8_signed", "limit(signed(a, 32) >> (b & 31), 8)", "limit(a >> (b & 31), 8)",
     "QNT8", [0xFFFFFFFC, 1, 0], 0xFFFFFFFE),
    ("sub8_polarity", '1 if name == "ADD8SAT" else -1', '1',
     "SUB8SAT", [2, 3, 0], 0xFF),
    ("requantization_tie", "2 * remainder >= divisor", "2 * remainder > divisor",
     "RQNT8", [0xFFFFFFFD, 0x10001, 0], 0xFFFFFFFE),
    ("dot2_saturation", "limit(dot(lanes(a, 16, 2), lanes(b, 16, 2)), 32)",
     "dot(lanes(a, 16, 2), lanes(b, 16, 2))", "DOT2SAT", [0x80008000, 0x80008000, 0], 0x7FFFFFFF),
    ("dot4su_unsigned", "[(b >> offset) & 255 for offset in range(0, 32, 8)]", "lanes(b, 8, 4)",
     "DOT4SU", [1, 0xFF, 0], 255),
)


def probe_command(source, name, args, expected):
    probe = """
import json, runpy, sys
path, op, args, expected = sys.argv[1:]
got = runpy.run_path(path)['execute_custom'](op, *json.loads(args))
print(json.dumps({'actual': got, 'expected': int(expected)}))
raise SystemExit(0 if got == int(expected) else 2)
"""
    return [sys.executable, "-B", "-I", "-c", probe, str(source), name, json.dumps(args), str(expected)]


def main():
    run_id = datetime.now(timezone.utc).strftime("k5-sim-mutations-%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    evidence = ROOT / "evidence" / run_id
    evidence.mkdir()
    work = ROOT / ".tooling" / run_id
    work.mkdir(parents=True)
    tracked = ROOT / "packages/fault-sim/custom.py"
    src = tracked.read_text(encoding="utf-8")
    outcomes = []
    for name, old, new, op, args, expected in CASES:
        if src.count(old) != 1:
            raise ValueError(f"mutation source changed: {name}")
        modified = src.replace(old, new, 1)
        mutant = work / f"{name}.py"
        mutant.write_text(modified, encoding="utf-8", newline="\n")
        patch = difflib.unified_diff(src.splitlines(True), modified.splitlines(True),
                                     "a/packages/fault-sim/custom.py", "b/packages/fault-sim/custom.py")
        (evidence / f"{name}.patch").write_text("".join(patch), encoding="utf-8", newline="\n")
        logs = {}
        for role, path in (("baseline", tracked), ("mutant", mutant)):
            run = subprocess.run(probe_command(path, op, args, expected), capture_output=True, timeout=15)
            for kind in ("stdout", "stderr"):
                (evidence / f"{name}.{role}.{kind}").write_bytes(getattr(run, kind))
            logs[role] = {"exit": run.returncode, **json.loads(run.stdout)} if run.returncode in (0, 2) else {
                "exit": run.returncode}
        outcomes.append({"id": name, "instruction": op, "inputs": args,
                         "detected": (logs["baseline"].get("actual") == expected
                                      and logs["baseline"]["exit"] == 0 and logs["mutant"]["exit"] == 2
                                      and logs["mutant"].get("actual") != expected), **logs})
    failed = int(not all(result["detected"] for result in outcomes))
    receipt = {"run_id": run_id, "exit": failed, "scope": "FaultSim v1 instruction arithmetic",
               "command": "python -B tests/run_sim_mutations.py",
               "source_sha256": sha256(tracked.read_bytes()).hexdigest(), "outcomes": outcomes,
               "files_sha256": {path.name: sha256(path.read_bytes()).hexdigest() for path in evidence.iterdir()}}
    (evidence / "receipt.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(run_id)
    return failed


if __name__ == "__main__":
    raise SystemExit(main())
