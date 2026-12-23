"""LAB04 on the PYNQ-Z2: compare the 720 board runs with the simulation, the reference and the B10 records.

  python3 -B tests/audit_lab04_board.py --receipts <folder from the board> --bundle <bundle folder> --approval "<owner's words>"
  python3 -B tests/audit_lab04_board.py --verify evidence/<run id>

The rule (docs/adr/0057-lab04-own-cores-and-board.md): every run must end, and every word that a core wrote to its status
register must be the word of the simulated run in the same clock cycle. Exact results and the comparisons with B10 are then
computed again from the board's own records. Runs in WSL, like the simulations.
"""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
import tarfile
from uuid import uuid4

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))
from lab04_checks import require  # noqa: E402
import lab04_shell as shells  # noqa: E402
import run_lab04_own as own  # noqa: E402
import run_lab04_registered as registered  # noqa: E402
from run_lab04 import sha  # noqa: E402

CONFIGS = tuple(shells.CONFIGS)


def load(folder, name):
    return json.loads((folder / name).read_bytes())


def simulated_run(folder, contract):
    """{key: (record, log)} of the registered simulation."""
    receipt = load(folder, "receipt.json")
    require(receipt["exit"] == 0 and receipt["part"] == "run" and receipt["extension_sha256"] == contract, "another simulated run")
    for name in ("runs.json", "traces.tar.gz"):
        require(receipt["files"][name] == sha((folder / name).read_bytes()), f"{name} of the simulated run changed")
    rows = load(folder, "runs.json")
    with tarfile.open(folder / "traces.tar.gz") as tar:
        return {m.name.removesuffix(".log"): (rows[m.name.removesuffix(".log")], tar.extractfile(m).read().decode()) for m in tar}


def events(log):
    """A log without the clock count of the simulator, which the board does not have."""
    return [row[:2] + row[3:] if row[0] == "PORT" else row for row in map(str.split, log.splitlines())]


def board_logs(folder, plan, plan_digest, host_digest):
    """{key: (record, log)} of the board. Checks that each file is complete and belongs to the plan; judges no result."""
    logs, clocks = {}, {}
    for build in plan["builds"]:
        for config in build["configs"]:
            record = load(folder, f"{config}.json")
            wanted = dict(config=config, bitstream_sha256=plan["files"][build["bitstream"]], tag=build["tag"], plan_sha256=plan_digest,
                          host_sha256=host_digest, traces_sha256=sha((folder / f"{config}.traces.npz").read_bytes()))
            require({k: record[k] for k in wanted} == wanted, f"{config}: the record does not belong to this plan")
            require(abs(record["clock_mhz"] - build["mhz"]) <= 0.01 * build["mhz"], f"{config}: clock {record['clock_mhz']} MHz")
            runs = {run["key"]: run for run in plan["runs"][config]}
            require(set(record["runs"]) == set(runs), f"{config}: other runs than planned")
            clocks[config] = record["clock_mhz"]
            with np.load(folder / f"{config}.traces.npz", allow_pickle=False) as traces:
                for key, row in record["runs"].items():
                    if "error" in row:
                        logs[key] = row, ""
                        continue
                    trace = traces[key]
                    logs[key] = row, shells.text_log(config, row, trace, trace[:, 1].tolist(), runs[key]["bss_end"])
    return logs, clocks


def compare(board, simulated):
    """{key: reason} for every run that did not repeat the simulation: words, cycles, end, stack and bad accesses."""
    require(set(board) == set(simulated), "the board and the simulation have other runs")
    differ = {}
    for key, (row, log) in board.items():
        if "error" in row:
            differ[key] = row["error"]
            continue
        mine, theirs = events(log), events(simulated[key][1])
        if row["overflow"] or not row["done"]:
            differ[key] = f"done {row['done']}, overflow {row['overflow']}"
        elif mine != theirs:
            first = next((i for i, (a, b) in enumerate(zip(mine, theirs)) if a != b), min(len(mine), len(theirs)))
            differ[key] = f"line {first}: board {mine[first:first + 1]}, simulation {theirs[first:first + 1]}"
    return differ


def controls(board, simulated):
    """The comparison must notice one changed bit in a word or in a cycle, a missing write and another end."""
    for key in [next(k for k in board if k.startswith(config)) for config in CONFIGS]:
        row, log = board[key]
        lines = log.splitlines()
        tag, cycle, ns, word = lines[len(lines) // 2].split()
        half = len(lines) // 2
        for changed in ([*lines[:half], f"{tag} {cycle} {ns} {int(word, 16) ^ 1:08x}", *lines[half + 1:]],
                        [*lines[:half], f"{tag} {int(cycle) ^ 1} {ns} {word}", *lines[half + 1:]],
                        lines[:half] + lines[half + 1:], [s.replace("status=1", "status=0") for s in lines]):
            require(key in compare(board | {key: (row, "\n".join(changed) + "\n")}, simulated), f"{key}: a changed run was not noticed")


def audit(folder, plan, plan_digest):
    reg, base, contract = own.extension()
    require(plan["extension_sha256"] == contract, "the bundle was made for another contract")
    build = load(ROOT / "evidence" / plan["bitstreams"], "receipt.json")
    require(build["exit"] == 0 and all(plan["files"][f"{s}.bit"] == row["bitstream_sha256"] and row["usable"]
                                       for s, row in build["shells"].items()), "the bitstreams are not those of the build receipt")
    simulated = simulated_run(ROOT / "evidence" / plan["simulated"], contract)
    board, clocks = board_logs(folder, plan, plan_digest, reg["locked_files"]["tests/lab04_board/host.py"])
    differ = compare(board, simulated)
    for key, (row, _) in board.items():
        planned = next(r for r in plan["runs"][key.split("_")[0]] if r["key"] == key)
        require(planned["memory_sha256"] == simulated[key][0]["memory_sha256"], f"{key}: another image than the simulated one")
    if not differ:
        controls(board, simulated)
    rows = {key: dict(status="ERROR", reason=row["error"], log="") if "error" in row else dict(status="OK", log=log)
            for key, (row, log) in board.items()}
    streams, b10 = registered.test_streams(base), registered.b10_records(base)
    first, second = registered.audit(base, rows, streams, b10), own.audit(reg, base, rows, streams, b10)
    return dict(runs=len(board), status_writes=sum(log.count("PORT ") for _, log in board.values()), runs_that_differ=differ,
                clock_mhz=clocks, same_as_the_simulation=not differ, exact_hops=first["exact_hops"] + second["exact_hops"],
                comparisons=second["comparisons"] + first["comparisons"],
                complete=not differ and first["complete"] and second["complete"])


def verify(folder):
    receipt = load(folder, "receipt.json")
    require(receipt["run_id"] == folder.name and receipt["files"] == {p.relative_to(folder).as_posix(): sha(p.read_bytes()) for p in
            sorted(folder.rglob("*")) if p.is_file() and p.name != "receipt.json"}, "receipt or file hashes")
    result = audit(folder / "board", load(folder, "plan.json"), sha((folder / "plan.json").read_bytes()))
    require(result == load(folder, "audit.json"), "the audit gives another result")
    registered.show(result)
    print(f"Verified {result['runs']} board runs with {result['status_writes']} status writes: {len(result['runs_that_differ'])} differ from "
          f"the simulation; {result['exact_hops']} exact hops; complete: {result['complete']}.")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--receipts", type=Path)
    parser.add_argument("--bundle", type=Path)
    parser.add_argument("--approval", help="the owner's own words that approved the board session")
    parser.add_argument("--note", default="", help="what else belongs in the receipt, for example a repeated transfer")
    parser.add_argument("--verify", type=Path)
    args = parser.parse_args()
    if args.verify:
        return 0 if verify(args.verify)["complete"] else 1
    if not (args.receipts and args.bundle and args.approval):
        parser.error("--receipts, --bundle and --approval are needed for a new audit")
    folder = ROOT / "evidence" / datetime.now(timezone.utc).strftime(f"lab04-board-%Y%m%dT%H%M%SZ-{uuid4().hex[:8]}")
    (folder / "board").mkdir(parents=True)
    for config in CONFIGS:
        for name in (f"{config}.json", f"{config}.traces.npz"):
            (folder / "board" / name).write_bytes((args.receipts / name).read_bytes())
    (folder / "plan.json").write_bytes((args.bundle / "plan.json").read_bytes())
    receipt = dict(run_id=folder.name, exit=1, evidence_level="BOARD_MEASURED", gate_credit=False, owner_approval=args.approval,
                   transport="commands typed in the owner's root Jupyter terminal; files over the private link (ADR 0057)", note=args.note)
    try:
        result = audit(folder / "board", load(folder, "plan.json"), sha((folder / "plan.json").read_bytes()))
        (folder / "audit.json").write_text(json.dumps(result, indent=1), encoding="utf8")
        receipt["exit"] = 0 if result["complete"] else 1
    finally:
        receipt["files"] = {p.relative_to(folder).as_posix(): sha(p.read_bytes()) for p in sorted(folder.rglob("*")) if p.is_file()}
        (folder / "receipt.json").write_text(json.dumps(receipt, indent=1), encoding="utf8")
    print(folder)
    verify(folder)
    return receipt["exit"]


if __name__ == "__main__":
    sys.exit(main())
