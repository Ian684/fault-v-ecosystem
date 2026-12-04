"""Check isolated CPU, DMA and compiler mutations against directed observations."""
import difflib
from datetime import datetime, timezone
import json
from pathlib import Path
import runpy
import subprocess
import sys
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fv import ROOT, load_profile, sha

sys.path.insert(0, str(ROOT / "packages/fault-sim"))

CASES = {
    "zero-register": ("fault-sim/core.py", "if rd:\n            self.registers", "if True:\n            self.registers", 0),
    "signed-branch": ("fault-sim/core.py", "4: signed(left, 32) < signed(right, 32)", "4: left < right", 8),
    "load-access-trap": ("fault-sim/core.py", "access_cause = 6 if reading else 7", "access_cause = 7", [6, 0, 0]),
    "dma-count": ("fault-sim/soc.py", 'if engine == "dma":\n            for i in range(regs["count"]):',
                  'if engine == "dma":\n            for i in range(regs["count"] - 1):', [[42, 77], 4]),
    "dma-alias": ("fault-sim/soc.py", "elif any(overlaps(source, regions[-1]) for source in regions[:-1]):",
                  "elif False:", 0x406),
    "dma-reset-busy": ("fault-sim/soc.py", "def reset(self):\n        self.jobs", "def reset(self):\n        if hasattr(self, 'jobs'):\n            return\n        self.jobs", [0, []]),
    "compiler-live-lifetime": ("fault-cc/workspace.py", 'if item["last_use"] >= at)', 'if item["last_use"] > at)', 80),
    "compiler-workspace-bound": ("fault-cc/workspace.py", 'left["offset"] + left["bytes"] > peak',
                                 'left["offset"] + left["bytes"] > peak + 4', "rejected"),
}


def observe(name, module):
    if "Machine" in module:
        words = {"zero-register": 0x00700013, "signed-branch": 0x0000c463, "load-access-trap": 0x00002083}
        cpu = module["Machine"]([words[name]])
        cpu.registers[1] = 0xffffffff
        cpu.step()
        return {"zero-register": cpu.registers[0], "signed-branch": cpu.pc,
                "load-access-trap": list(cpu.halt) if cpu.halt else None}[name]
    if "WordBus" in module:
        profile, _ = load_profile("fv1-asic-core")
        bus = module["WordBus"](profile)
        dma = profile["mmio"]["dma_base"]
        src, dst = 0x10000000, 0x10010000
        for offset, value in ((0, 42), (4, 77)):
            bus.write(src + offset, value)
            bus.write(dst + offset, 0)
        for offset, value in ((8, src), (16, src if name == "dma-alias" else dst), (20, 2), (0, 1)):
            bus.write(dma + offset, value)
        if name == "dma-reset-busy":
            bus.reset()
            return [bus.read(dma + 4), bus.events]
        status = bus.read(dma + 4)
        if name == "dma-alias":
            return status
        return [[bus.read(dst), bus.read(dst + 4)], len(bus.events)]
    if name == "compiler-live-lifetime":
        pin = (ROOT / "evidence/k3-cc-v1-20261204T113154Z-6d2863b1/lower.stdout").read_bytes()
        if sha(pin) != "8633825f5a2ee7bb1067f429bb79f54f900542a067aacbe0cf91eb80bcbf83ac":
            raise ValueError("classification-head input hash differs")
        try:
            return module["allocate"](json.loads(pin), "reuse")[2]["peak_bytes"]
        except ValueError as exc:
            return {"allocation_rejected": str(exc)}
    try:
        module["validate"]({"value": {"offset": 0, "bytes": 8, "first_use": 0, "last_use": 1}}, 4)
    except ValueError:
        return "rejected"
    return "accepted"


def main():
    run_id = datetime.now(timezone.utc).strftime("k5-subsystem-mutations-%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    folder = ROOT / "evidence" / run_id
    folder.mkdir()
    work = ROOT / ".tooling" / run_id
    work.mkdir(parents=True)
    outcomes = []
    for name, (relative, old, new, expected) in CASES.items():
        source = ROOT / "packages" / relative
        original = source.read_text(encoding="utf-8")
        if original.count(old) != 1:
            raise ValueError(f"ambiguous mutation: {name}")
        changed = original.replace(old, new, 1)
        mutant = work / f"{name}.py"
        mutant.write_text(changed, encoding="utf-8", newline="\n")
        patch = difflib.unified_diff(original.splitlines(True), changed.splitlines(True),
                                     f"a/packages/{relative}", f"b/packages/{relative}")
        (folder / f"{name}.patch").write_text("".join(patch), encoding="utf-8", newline="\n")
        outcomes.append({"id": name, "source_sha256": sha(source.read_bytes()), "expected": expected})
        row = outcomes[-1]
        for role, path in (("baseline", source), ("mutant", mutant)):
            proc = subprocess.run([sys.executable, "-B", "-I", str(Path(__file__).resolve()), name, str(path)],
                                  cwd=ROOT, capture_output=True, timeout=20)
            for kind in ("stdout", "stderr"):
                (folder / f"{name}.{role}.{kind}").write_bytes(getattr(proc, kind))
            row[role] = {"exit": proc.returncode}
            if proc.returncode in (0, 2) and proc.stdout:
                row[role]["actual"] = json.loads(proc.stdout)["actual"]
        row["detected"] = row["baseline"] == {"exit": 0, "actual": expected} and row["mutant"]["exit"] == 2
    status = int(not all(row["detected"] for row in outcomes))
    receipt = {"run_id": run_id, "exit": status, "cases": outcomes,
               "files_sha256": {path.name: sha(path.read_bytes()) for path in folder.iterdir()}}
    (folder / "receipt.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(run_id)
    return status


if __name__ == "__main__":
    if len(sys.argv) == 3:
        name, file = sys.argv[1:]
        actual = observe(name, runpy.run_path(file))
        print(json.dumps({"actual": actual}))
        raise SystemExit(0 if actual == CASES[name][3] else 2)
    raise SystemExit(main())
