"""Inject faults during execution of the pinned Scenario A firmware."""
from datetime import datetime, timezone
import json
import sys
from uuid import uuid4

from run_rtl import ROOT, load_profile, sha
from fv import read_json

SOURCE = "k8-scenario-a-v1-20261204T121247Z-724fc8bf"


def main():
    for package in ("fault-sdk", "fault-sim", "fault-debug"):
        sys.path.insert(0, str(ROOT / "packages" / package))
    import core
    from firmware import inspect
    from soc import WordBus
    from trace import compare

    pin = ROOT / "evidence" / SOURCE
    raw = (pin / "app/firmware.fvp").read_bytes()
    archived = (pin / "scenario-a.jsonl").read_bytes()
    receipt = read_json((pin / "receipt.json").read_bytes())
    if sha(raw) != receipt["package_sha256"] or sha(archived) != receipt["files_sha256"]["scenario-a.jsonl"]:
        raise ValueError("Scenario A reference evidence changed")
    original = [json.loads(line) for line in archived.splitlines()]
    profile, lock = load_profile("fv1-asic-core")
    _, binary = inspect(raw, profile, lock)
    words = [int.from_bytes(binary[i:i+4], "little") for i in range(0, len(binary), 4)]
    scratch = next(item["base"] for item in profile["memory_map"] if item["name"] == "scratch")

    def capture(bus):
        commits, halt = core.run(words, bus)
        rows = [{"type": "commit", "seq": i, "pc": pc, "insn": insn, "rd": rd, "value": value, "write": bool(write)}
                for i, (pc, insn, rd, value, write) in enumerate(commits)]
        rows.append({"type": "halt", "seq": len(commits), "halt": list(halt), "output": bus.output,
                     "dma_transactions": [list(row) for row in bus.events],
                     "accelerator_transactions": [list(row) for row in bus.accelerator_events]})
        return [original[0], *rows]

    normal = capture(WordBus(profile))
    if normal != original:
        raise ValueError("baseline execution differs from archived Scenario A")
    run = datetime.now(timezone.utc).strftime("k5-debug-execution-%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    folder = ROOT / "evidence" / run
    folder.mkdir()
    reference = folder / "reference.jsonl"
    reference.write_bytes(archived)
    engine = core.execute_custom
    injected = {}

    def dot(operation, *values):
        result = engine(operation, *values)
        return result ^ 1 if operation == "DOT4" else result

    def find_commit(mask, instruction, value=None, last=False):
        matches = [event["seq"] for event in original[1:-1] if event["insn"] & mask == instruction
                   and (value is None or event["value"] == value)]
        if not matches:
            raise ValueError("expected reference instruction missing")
        return matches[-1] if last else matches[0]

    def verify(name, rows, sequence, field):
        candidate = folder / (name + ".jsonl")
        candidate.write_bytes(b"".join((json.dumps(row, sort_keys=True) + "\n").encode("ascii") for row in rows))
        result = compare(reference, candidate, read_json)["first_difference"]
        if (not result or result["sequence"] != sequence or result["field"] != field
                or result["preceding_equal"] != original[max(1, sequence - 7):sequence + 1]):
            raise ValueError(f"{name}: incorrect first divergence {result}")
        injected[name] = result

    class FaultBus(WordBus):
        def __init__(self, read_address=None, write_address=None):
            super().__init__(profile)
            self.read_address = read_address
            self.write_address = write_address

        def read(self, addr, size=4):
            value = super().read(addr, size)
            return value ^ 1 if addr == self.read_address else value

        def write(self, addr, value, size=4):
            super().write(addr, value ^ 1 if addr == self.write_address else value, size)

    core.execute_custom = dot
    try:
        verify("dot4_result", capture(WordBus(profile)), find_commit(0xfe00707f, 0x0b), "value")
    finally:
        core.execute_custom = engine
    for index, value in enumerate((0x04030201, 0x0403feff)):
        verify(f"scratch_word_{index}", capture(FaultBus(read_address=scratch + index * 4)),
               find_commit(0x707f, 0x2003, value, last=True), "value")
    for name in ("gpio_out", "uart_data"):
        verify(name, capture(FaultBus(write_address=profile["mmio"][name])), original[-1]["seq"], f"output.{name}")
    data = {"run_id": run, "exit": 0, "source": SOURCE, "package_sha256": sha(raw),
            "evidence_level": "SIM", "hardware_commit": profile["hardware_commit"],
            "contract_sha256": lock["contract_sha256"], "first_differences": injected,
            "files_sha256": {file.name: sha(file.read_bytes()) for file in sorted(folder.iterdir())}}
    (folder / "receipt.json").write_text(json.dumps(data, indent=2) + "\n", encoding="ascii", newline="\n")
    print(run, {name: (item["sequence"], item["field"]) for name, item in injected.items()})


if __name__ == "__main__":
    main()
