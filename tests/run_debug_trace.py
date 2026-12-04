"""Exercise deterministic trace replay and deliberate single-record trace mutations."""
import argparse
from copy import deepcopy
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import sys
from uuid import uuid4

from run_rtl import ROOT, execute, sha


def serialize(rows):
    return "".join(json.dumps(row, sort_keys=True) + "\n" for row in rows).encode("ascii")


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("package", type=Path)
    cli.add_argument("--replay-suite", type=Path, help="SDK repeatability directory containing distinct example packages")
    args = cli.parse_args()
    run_id = datetime.now(timezone.utc).strftime("k5-debug-trace-%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    folder = ROOT / "evidence" / run_id
    folder.mkdir()
    fw = str(args.package.resolve())
    raw = folder / "reference.jsonl"
    base = [sys.executable, "-B", str(ROOT / "fv.py")]
    target = ["--target", "fv1-asic-core", "--trace", str(raw)]
    execute([*base, "sim", "run", fw, *target], folder, "sim")
    execute([*base, "sim", "replay", fw, *target], folder, "replay")
    equal = json.loads(execute([*base, "debug", "diff", str(raw), str(raw)], folder, "equal"))
    if equal["equal"] is not True:
        raise ValueError("deterministic trace differs from itself")
    rows = [json.loads(line) for line in raw.read_bytes().splitlines()]
    write = next(i for i, row in enumerate(rows) if row.get("write"))
    terminal = len(rows) - 1

    def change(name, position, field, new):
        variant = deepcopy(rows)
        variant[position][field] = new
        return name, variant, rows[position]["seq"], field

    faults = [
        change("wrong_rd", write, "rd", 31 if rows[write]["rd"] != 31 else 30),
        change("wrong_value", write, "value", rows[write]["value"] ^ 1),
        change("wrong_opcode", write + 1, "insn", rows[write + 1]["insn"] ^ 0x1000),
        change("wrong_pc", write + 2, "pc", rows[write + 2]["pc"] ^ 4),
        change("missing_dma", terminal, "dma_transactions", rows[-1]["dma_transactions"][:-1]),
        change("wrong_stop", terminal, "halt", [1, rows[-1]["halt"][1], 0]),
    ]
    checked = {}
    for name, variant, sequence, field in faults:
        path = folder / f"{name}.jsonl"
        path.write_bytes(serialize(variant))
        result = subprocess.run([*base, "debug", "diff", str(raw), str(path)], capture_output=True, timeout=15)
        (folder / f"{name}.stdout").write_bytes(result.stdout)
        (folder / f"{name}.stderr").write_bytes(result.stderr)
        difference = json.loads(result.stdout)["first_difference"]
        if (result.returncode != 1 or not difference or difference["sequence"] != sequence
                or difference["field"].split("[")[0] != field or len(difference["preceding_equal"]) > 8):
            raise ValueError(f"trace differential missed the directed mutation {name}")
        checked[name] = {"sequence": sequence, "field": difference["field"]}
    bad_sequence = deepcopy(rows)
    bad_sequence[1]["seq"] += 1
    bad_identity = deepcopy(rows)
    bad_identity[0]["target"] = "fv1-fpga-demo"
    unknown = deepcopy(rows)
    unknown[write]["value"] = "x"
    negatives = [
        ("truncated_record", raw.read_bytes()[:-4], b"truncated trace record"),
        ("missing_halt", serialize(rows[:-1]), b"no terminal record"),
        ("bad_sequence", serialize(bad_sequence), b"trace record sequence differs"),
        ("wrong_identity", serialize(bad_identity), b"trace target, package or schema identity differs"),
        ("unknown_word", serialize(unknown), b"invalid retirement"),
    ]
    for name, data, message in negatives:
        path = folder / f"{name}.jsonl"
        path.write_bytes(data)
        result = subprocess.run([*base, "debug", "diff", str(raw), str(path)], capture_output=True, timeout=15)
        (folder / f"{name}.stdout").write_bytes(result.stdout)
        (folder / f"{name}.stderr").write_bytes(result.stderr)
        if result.returncode != 1 or result.stdout or message not in result.stderr:
            raise ValueError(f"trace parser did not reject {name}")
    replayed = {}
    if args.replay_suite:
        for package in sorted(args.replay_suite.resolve().glob("*/example.fvp")):
            name = package.parent.name
            output = folder / f"replay_{name}.jsonl"
            options = ["--target", "fv1-asic-core", "--trace", str(output)]
            execute([*base, "sim", "run", str(package), *options], folder, f"run_{name}")
            execute([*base, "sim", "replay", str(package), *options], folder, f"replay_{name}")
            comparison = json.loads(execute([*base, "debug", "diff", str(output), str(output)],
                                           folder, f"diff_{name}"))
            if not comparison["equal"]:
                raise ValueError(f"validated replay differs for {name}")
            replayed[name] = sha(package.read_bytes())
        if len(set(replayed.values())) < 10:
            raise ValueError("replay suite requires ten distinct firmware packages")
    receipt = {"run_id": run_id, "exit": 0, "package_sha256": sha(Path(fw).read_bytes()),
               "scope": "Functional replay, deliberately changed trace records and malformed JSONL controls.",
               "retirements": terminal - 1, "first_differences": checked,
               "rejected_fixtures": [name for name, _, _ in negatives], "replayed_suite": replayed,
               "files_sha256": {path.name: sha(path.read_bytes()) for path in folder.iterdir() if path.is_file()}}
    (folder / "receipt.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps({key: value for key, value in receipt.items() if key != "files_sha256"}))


if __name__ == "__main__":
    main()
