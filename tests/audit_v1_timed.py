"""Every archived v1 RTL log against the clocked FaultSim (packages/fault-sim/v1_timed.py).

The firmware of each archived run is executed again in FaultSim. Compared with the log: the number of retirements of
every boot (a program that polls an engine or the UART retires one loop more or less when the timing is wrong), the
cycles between the GPIO marks 1 and 2, the UART bytes, the port requests of both engines, and, where the log has them,
the cycle of every single retirement. The four networks of the older backends run with the lab input of their recorded
window. The rules of the model come from the RTL source. No log was used to find them.

Then known errors are put into the model. Each of them has to disagree with at least one log, except for those listed in
UNSEEN: these logs cannot show them, and tests/run_v1_timed.py does.

  .tooling/fault-cc-env/Scripts/python.exe -X utf8 -B tests/audit_v1_timed.py [--trial] [--jobs 3]     about 1 minute
"""
import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime, timezone
from functools import cache
from hashlib import sha256
import json
from pathlib import Path
import re
import sys
import tempfile
import types
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "packages/fault-sim"), str(ROOT / "packages/fault-sdk")]
from fv import load_profile  # noqa: E402
from firmware import inspect  # noqa: E402
from soc import LabInput  # noqa: E402

# Final RTL runs of the packed and scalar network packages. The new run holds their lab input: parameters, then window.
NETWORKS = {"k8-scenario-b-gpio-20261207T130453Z-4c97e506": "kws10_primary_flat", "k8-scenario-b-gpio-20261210T033214Z-d88507ae": "kws10_gap",
            "k8-scenario-b-gpio-20261207T124347Z-8447eeda": "pu3_gap", "k8-scenario-b-gpio-20261210T035438Z-e74a2e2b": "pu3_flat"}
LAB_INPUT = ROOT / "evidence/v1-timed-rtl-20261222T222454Z-73c72555"
FAMILIES = ("k1-soc-2*", "k2-job-hal-*", "k2-nn-v1-*", "k2-sdk-*", "k2-soc-programs-*", "k3-cc-v1-*", "k4-os-*")
SOURCE = ROOT / "packages/fault-sim/v1_timed.py"
SHORT = 20_000                  # retirements of the logs that the planted errors run on
FAULTS = {
    "one DMA word takes a cycle more": ("self.phase, self.want, self.counted = 0, cycle + PORT, cycle + PORT",
                                        "self.phase, self.want, self.counted = 0, cycle + PORT + 1, cycle + PORT"),
    "one DOT4 word takes a cycle less": ("self.phase, self.want, self.counted = 0, pushed + 1, pushed + 4",
                                         "self.phase, self.want, self.counted = 0, pushed, pushed + 4"),
    "the DOT4 sum is written a cycle early": ("self.phase, self.want = 2, pushed + 4", "self.phase, self.want = 2, pushed + 3"),
    "the CPU always goes first": ("key=lambda index: (index - self.last - 1) % 3", "key=lambda index: index"),
    "the engines never wait for the CPU": ("self.free, self.last = cycle + PORT, owner",
                                           "self.free, self.last = cycle + (0 if owner == CPU else PORT), owner"),
    "a job ends at the first look at its status": ("if job.ends is not None and job.ends <= cycle:",
                                                   "if job.ends is not None or not self.grant() and job.ends:"),
    "STATUS reads done a cycle late": ("job.ends is not None and job.ends <= cycle", "job.ends is not None and job.ends < cycle"),
    "PROGRESS counts a word a cycle early": ("(cycle < self.counted)", "(cycle < self.counted - 1)"),
    "a job starts a cycle late": ('Job(engine, self.jobs[engine]["count"], self.now + REQUEST + 1)',
                                  'Job(engine, self.jobs[engine]["count"], self.now + REQUEST + 2)'),
    "the status word does not use the port": (' or addr == self.mmio["program_status"]:', ":"),
    "a UART frame is one bit shorter": ("10 * (uart_clocks_per_bit", "9 * (uart_clocks_per_bit"),
    "RQNT8 takes eight cycles": ('"DOT8", "RQNT8"}', '"DOT8"}'),
}
UNSEEN = ["the DOT4 sum is written a cycle early", "the CPU always goes first", "STATUS reads done a cycle late",
          "PROGRESS counts a word a cycle early", "a UART frame is one bit shorter", "RQNT8 takes eight cycles"]


@cache
def model(fault=None):
    source = SOURCE.read_text(encoding="utf-8")
    if fault:
        old, new = FAULTS[fault]
        if source.count(old) != 1:
            raise ValueError(f"the planted error does not fit the source: {fault}")
        source = source.replace(old, new)
    module = types.ModuleType("v1_timed_under_audit")
    exec(compile(source, str(SOURCE), "exec"), module.__dict__)
    return module


def observations(text):
    """Per boot: retirements, marks, UART bytes, engine requests, retirement edges relative to the first one.

    FV_FINAL ends a boot. The boot number inside the other lines is not used: Verilator printed -1 in some first boots."""
    boots, marks, uart, requests, edges = [], [], [], Counter(), []
    for line in text.splitlines():
        word, *fields = line.split() or [""]
        if word == "FV_TIMING":
            marks.append((int(fields[1]), int(fields[2])))
        elif word == "FV_UART":
            uart.append(int(fields[1], 16))
        elif word in ("FV_DMA_READ", "FV_DMA_WRITE", "FV_ACC_READ", "FV_ACC_WRITE"):
            requests[word[3:6]] += 1
        elif word == "FV_PROFILE_EVENT" and fields[2] == "RETIRE":
            edges.append(int(fields[1]))
        elif word == "FV_FINAL":
            boots.append({"retired": int(fields[-1]), "marks": marks, "uart": uart, "requests": dict(requests),
                          "edges": [cycle - edges[0] for cycle in edges] if edges else None})
            marks, uart, requests, edges = [], [], Counter(), []
    return boots


def simulate(run, fault=None):
    timed, rom = model(fault), run["rom"]
    words, edges = [int.from_bytes(rom[i:i + 4], "little") for i in range(0, len(rom), 4)], any(boot["edges"] for boot in run["boots"])
    requests, cycles = Counter(), []

    class Counted(timed.TimedBus):
        def start(self, engine):
            super().start(engine)
            if self.jobs[engine]["status"] & 1:
                count = self.jobs[engine]["count"]
                requests[engine[:3].upper()] += 2 * count + (engine != "dma")
    bus = Counted(load_profile("fv1-asic-core")[0], uart_clocks_per_bit=run["clks"], trace_jobs=False)
    if run["lab_input"]:
        bus.gpio_input = LabInput(run["lab_input"])
    retired, halt = timed.run(words, bus, max_steps=30_000_000, retire=(lambda cycle, _: cycles.append(cycle)) if edges else None)
    return {"retired": retired, "windows": timed.windows(bus.marks), "uart": bus.uart, "requests": dict(requests),
            "edges": [cycle - cycles[0] for cycle in cycles] if edges else None}


def differences(boots, got):
    found = []
    for index, boot in enumerate(boots):
        starts, windows = None, []
        for value, cycle in boot["marks"]:
            if value == 1:
                starts = cycle
            elif value == 2 and starts is not None:
                windows.append(cycle - starts)
                starts = None
        for name in ("retired", "uart", "requests", "edges"):
            if boot[name] is not None and got[name] != boot[name]:
                found.append(f"boot {index}: {name}")
        if boot["marks"] and windows != got["windows"]:
            found.append(f"boot {index}: marker intervals {windows} != {got['windows']}")
    return found


def archived(folder):
    """The image and log of one run, checked against its receipt, or the reason why there is nothing to compare."""
    receipt = json.loads((folder / "receipt.json").read_bytes())
    listed = receipt.get("files_sha256", {})

    def checked(path):
        raw, name = path.read_bytes(), path.relative_to(folder).as_posix()
        if listed.get(name, sha256(raw).hexdigest()) != sha256(raw).hexdigest():
            raise ValueError(f"{folder.name}: {name} differs from its receipt")
        return raw
    lab_input, model_name = b"", NETWORKS.get(folder.name)
    if model_name:
        log = folder / "rtl-verilator-run.stdout"
        rom = inspect(checked(folder / "firmware.fvp"), *load_profile("fv1-asic-core"))[1]
        lab_input = (LAB_INPUT / model_name / "gpio-input.bin").read_bytes()
        weights = json.loads((LAB_INPUT / model_name / "deployment.json").read_bytes())["gpio"]["parameter_bytes"]
        if [sha256(part).hexdigest() for part in (lab_input[:weights], lab_input[weights:])] != [
                receipt["parameter_sha256"], receipt["input_sha256"]]:
            raise ValueError(f"{folder.name}: another lab input")
    else:
        found = [(app, app / "rtl" / f"{tool}.stdout") for app in (folder, folder / "app") for tool in ("xsim", "verilator-run")
                 if (app / "firmware.bin").is_file() and (app / "rtl" / f"{tool}.stdout").is_file()]
        if not found:
            return None, "no image with an RTL log"
        app, log = found[0]
        rom = checked(app / "firmware.bin")
    text = checked(log).decode("utf-8", errors="replace")
    if "FV_SOC_DONE" not in text:
        return None, "the simulation did not finish"
    wrapper = next((path for path in log.parent.glob("*configured_soc_bench.sv")), None)
    clks = int(re.search(r"\.CLKS\((\d+)\)", wrapper.read_text(encoding="ascii"))[1]) if wrapper else 217
    return {"rom": rom, "log_sha256": sha256(checked(log)).hexdigest(), "clks": clks,
            "lab_input": lab_input, "boots": observations(text)}, None


def audit(folder):
    run, reason = archived(folder)
    if run is None:
        return {"run": folder.name, "skipped": reason}
    got = simulate(run)
    return {"run": folder.name, "image_sha256": sha256(run["rom"]).hexdigest(), "log_sha256": run["log_sha256"],
            "uart_clocks_per_bit": run["clks"], "boots": len(run["boots"]), "retired": got["retired"],
            "marker_intervals": got["windows"] if any(boot["marks"] for boot in run["boots"]) else None,
            "uart_bytes": len(got["uart"]), "engine_requests": got["requests"],
            "edges_compared": sum(len(boot["edges"] or ()) for boot in run["boots"]),
            "differences": differences(run["boots"], got)}


def sensitivity(work):
    """How many of the short logs disagree with a model that has one planted error."""
    fault, folders = work
    wrong = 0
    for folder in folders:
        run, _ = archived(folder)
        try:
            wrong += bool(differences(run["boots"], simulate(run, fault)))
        except Exception:
            wrong += 1
    return {"error": fault, "logs": len(folders), "logs_that_disagree": wrong}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--jobs", type=int, default=3)
    parser.add_argument("--trial", action="store_true", help="keep no receipt")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="audit-v1-timed-") as trial:
        run_id = datetime.now(timezone.utc).strftime(f"v1-timed-audit-%Y%m%dT%H%M%SZ-{uuid4().hex[:8]}")
        out = (Path(trial) if args.trial else ROOT / "evidence") / run_id
        out.mkdir()
        profile, lock = load_profile("fv1-asic-core")
        result = {"run_id": run_id, "exit": 1, "evidence_level": "SIM", "hardware_commit": profile["hardware_commit"],
                  "contract_sha256": lock["contract_sha256"],
                  "boundary": "FaultSim with a clock against archived logs of the pinned v1 RTL; no new RTL run"}
        folders = [ROOT / "evidence" / name for name in NETWORKS]           # the longest first
        folders += [folder for family in FAMILIES for folder in sorted((ROOT / "evidence").glob(family))
                    if (folder / "receipt.json").is_file()]
        with ProcessPoolExecutor(args.jobs) as pool:
            rows = list(pool.map(audit, folders))
            compared = [row for row in rows if "skipped" not in row]
            short = [ROOT / "evidence" / row["run"] for row in compared if row["retired"] <= SHORT and row["engine_requests"]]
            short += [ROOT / "evidence" / row["run"] for row in compared if row["retired"] <= SHORT and not row["engine_requests"]][-4:]
            controls = list(pool.map(sensitivity, [(fault, short) for fault in FAULTS]))
        wrong = [row["run"] for row in compared if row["differences"]]
        blind = [row["error"] for row in controls if not row["logs_that_disagree"]]
        with_jobs = [row for row in compared if row["engine_requests"]]
        result.update(logs=len(compared), logs_with_engine_jobs=len(with_jobs), images=len({row["image_sha256"] for row in compared}),
                      retirements=sum(row["retired"] * row["boots"] for row in compared),
                      retirement_edges=sum(row["edges_compared"] for row in compared),
                      retirement_edges_with_engine_jobs=sum(row["edges_compared"] for row in with_jobs),
                      engine_requests=sum(sum(row["engine_requests"].values()) * row["boots"] for row in with_jobs),
                      skipped=dict(Counter(row["skipped"] for row in rows if "skipped" in row)),
                      uart_bytes=sum(row["uart_bytes"] * row["boots"] for row in compared),
                      logs_that_differ=wrong, planted_errors=controls, planted_errors_these_logs_cannot_show=blind,
                      exit=int(bool(wrong or blind != UNSEEN or not with_jobs)))
        (out / "logs.json").write_text(json.dumps(rows, indent=1) + "\n", encoding="utf-8", newline="\n")
        sources = [Path(__file__).resolve(), *(ROOT / "packages/fault-sim" / name for name in
                                               ("v1_timed.py", "v1_cycles.py", "soc.py", "core.py", "bus.py", "custom.py"))]
        result["software_sha256"] = {p.relative_to(ROOT).as_posix(): sha256(p.read_bytes()).hexdigest() for p in sources}
        result["files_sha256"] = {"logs.json": sha256((out / "logs.json").read_bytes()).hexdigest()}
        (out / "receipt.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8", newline="\n")
        print(json.dumps({key: value for key, value in result.items() if key != "software_sha256"}, indent=1))
        return result["exit"]


if __name__ == "__main__":
    sys.exit(main())
