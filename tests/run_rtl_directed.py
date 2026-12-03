"""Compare directed Fault-V v1 CPU programs against two pinned RTL profiles."""
import argparse
from datetime import datetime, timezone
from itertools import zip_longest
import json
from pathlib import Path
import sys
from uuid import uuid4

from isa_cases import INITIAL, RAM, cases
from run_rtl import ROOT, TARGETS, UNITS, execute, hardware_blob, load_profile, sha
from run_sdk_smoke import module_at


def expected_vectors(vectors):
    core = module_at("directed_core", ROOT/"packages/fault-sim/core.py")
    from bus import Ram

    class TraceRam(Ram):
        def __init__(self):
            super().__init__(((RAM, RAM + 16),))
            for index, value in enumerate(INITIAL):
                super().write(RAM + index*4, value)
            self.events = []

        def write(self, addr, data, size=4):
            super().write(addr, data, size)
            lane = addr & 3
            self.events.append(("WRITE", addr & ~3, data << (8*lane), ((1 << size) - 1) << lane))

    answer = []
    for _, program in vectors:
        memory = TraceRam()
        machine = core.Machine(program, memory)
        for _ in range(256):
            commit = machine.step()
            if machine.halt is not None:
                memory.events.append(("HALT", *machine.halt))
                answer.append(memory.events)
                break
            memory.events.append(("COMMIT", *commit))
        else:
            raise ValueError("reference did not halt")
    return answer


def compare(text, vectors, expected):
    seen = [[] for _ in vectors]
    completed = []
    previous = 0
    for line in text.splitlines():
        if not line.startswith("FV_"):
            continue
        kind, index, *fields = line.split()
        if kind == "FV_DIRECTED":
            completed.append(int(index))
            continue
        case = int(index)
        widths = {"FV_WRITE": 3, "FV_COMMIT": 5, "FV_HALT": 3}
        if (completed or not 0 <= case < len(vectors) or case < previous
                or kind not in widths or len(fields) != widths[kind]):
            raise ValueError(f"invalid RTL record: {line}")
        previous = case
        seen[case].append((kind[3:], *(int(value, 16) for value in fields)))
    if completed != [len(vectors)] or "Fatal:" in text:
        raise ValueError(f"incomplete directed run: {completed}")
    for (name, program), reference, observed in zip(vectors, expected, seen):
        for index, (a, b) in enumerate(zip_longest(reference, observed)):
            if a != b:
                raise ValueError(f"first difference case={name} event={index} expected={a} observed={b}; "
                                 f"image={[f'{word:08x}' for word in program]}")
    return sum(len(items) - 1 for items in seen)


def main():
    cli = argparse.ArgumentParser()
    cli.add_argument("--hardware", required=True, type=Path)
    cli.add_argument("--vivado", required=True, type=Path)
    args = cli.parse_args()
    vectors = list(cases())
    expected = expected_vectors(vectors)
    if not 100 <= len(vectors) <= 256 or max(len(p) for _, p in vectors) > 64:
        raise ValueError("production vector dimensions outside RTL testbench bounds")
    run_id = datetime.now(timezone.utc).strftime("k2-isa-%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    folder = ROOT/"evidence"/run_id
    folder.mkdir()
    bench = ROOT/"tests/rtl/tb_cpu_directed.sv"
    (folder/"cases.json").write_text(json.dumps([{"name": name, "program": program, "expected": answer}
                                                 for (name, program), answer in zip(vectors, expected)], indent=2))
    def tool(name):
        return str(args.vivado.resolve()/(f"{name}.bat" if sys.platform == "win32" else name))

    results = []
    for target in sorted(TARGETS):
        profile, lock = load_profile(target)
        work = folder/target
        work.mkdir()
        prefix = ("final/design/rtl/" if target == "fv1-asic-core" else
                  "demo/fault-v-cnn-demo-v1.0/cnn_build/rtl/")
        result = {"target": target, "hardware_commit": profile["hardware_commit"],
                  "contract_sha256": lock["contract_sha256"], "exit": 1, "rtl_sha256": {}}
        try:
            for unit in UNITS:
                path = prefix + unit + ".sv"
                raw = hardware_blob(args.hardware, profile["hardware_commit"], path)
                checksum = sha(raw)
                if checksum != lock["source_sha256"][path]:
                    raise ValueError(f"source identity mismatch: {path}")
                result["rtl_sha256"][path] = checksum
                (work/(unit + ".sv")).write_bytes(raw)
            (work/bench.name).write_bytes(bench.read_bytes())
            (work/"count.txt").write_text(f"{len(vectors)}\n", encoding="ascii")
            (work/"lengths.mem").write_text("".join(f"{len(p):08x}\n" for _, p in vectors), encoding="ascii")
            (work/"programs.mem").write_text("".join(f"{word:08x}\n" for _, p in vectors
                                                     for word in p+[0]*(64-len(p))), encoding="ascii")
            execute([tool("xvlog"), "--sv", *(unit+".sv" for unit in UNITS), bench.name], work, "xvlog")
            execute([tool("xelab"), "tb_cpu_directed", "-s", "cpu_directed", "--mt", "off"], work, "xelab")
            output = execute([tool("xsim"), "cpu_directed", "-runall"], work, "xsim")
            compared = compare(output, vectors, expected)
            result.update(exit=0, cases=len(vectors), commit_and_write_records=compared)
        except (ValueError, OSError, RuntimeError) as exc:
            result["error"] = str(exc)
        results.append(result)
    inputs = ["packages/fault-sim/"+p for p in ("core.py", "custom.py", "bus.py")] + [
        "tests/isa_cases.py", "tests/run_rtl.py", "tests/run_rtl_directed.py", "tests/rtl/tb_cpu_directed.sv"]
    receipt = {"run_id": run_id, "exit": int(any(row["exit"] for row in results)), "evidence_level": "SIM",
               "boundary": "Architectural commits, memory writes and halt PC, address and cause",
               "golden_case_count": len(vectors), "results": results,
               "software_sha256": {p: sha((ROOT/p).read_bytes()) for p in inputs},
               "files_sha256": {p.relative_to(folder).as_posix(): sha(p.read_bytes())
                                  for p in [folder/"cases.json", *folder.glob("*/*")]
                                  if p.is_file() and p.suffix in {".json",".stdout",".stderr",".txt",".mem"}}}
    (folder/"receipt.json").write_text(json.dumps(receipt, indent=2)+"\n")
    print(json.dumps({"run_id": run_id, "exit": receipt["exit"], "results": [
        {k: v for k, v in row.items() if k != "rtl_sha256"} for row in results]}, indent=2))
    return receipt["exit"]


if __name__ == "__main__":
    sys.exit(main())
