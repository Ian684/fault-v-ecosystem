"""Held-out check of the O01 retirement-timing rules on archived v1 packages that were NOT used to derive them.

The rules in packages/fault-sim/v1_cycles.py were fixed on the five FROZEN packages. This script takes every other
archived k3-cc-v1 package at the same hardware pin, predicts each retirement edge with the unchanged rules, re-runs the
package on the pinned v1 RTL (XSim, same bench as o01_rtl.py) and compares edge by edge. Packages whose instruction
stream leaves the model's stated scope (jobs, external input, UART polling) are recorded as out of scope, not run.
Usage: python -B tests/o01_holdout.py <run-id>
"""
import csv
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import sys
import tempfile

import o01_rtl
from o01_rtl import ROOT, PIN, digest

sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "packages/fault-sdk"))
sys.path.insert(0, str(ROOT / "packages/fault-sim"))
from fv import load_profile  # noqa: E402
from firmware import inspect  # noqa: E402
from core import run  # noqa: E402
from soc import WordBus  # noqa: E402
from v1_cycles import timeline, FROZEN  # noqa: E402


def candidates(profile, lock):
    seen = set()
    for folder in sorted((ROOT / "evidence").glob("k3-cc-v1-*")):
        pkg, packet = folder / "app/firmware.fvp", folder / "app/rtl/packet.hex"
        if not (pkg.is_file() and packet.is_file()):
            continue
        receipt = json.loads((folder / "receipt.json").read_bytes())
        package = digest(pkg)
        if receipt.get("exit") != 0 or receipt.get("hardware_commit") != PIN or package in FROZEN or package in seen:
            continue
        seen.add(package)
        _, rom = inspect(pkg.read_bytes(), profile, lock)
        if bytes.fromhex(packet.read_text())[6:-4] != rom:
            raise ValueError(f"{folder.name}: UART image differs from the package")
        words = [int.from_bytes(rom[i:i + 4], "little") for i in range(0, len(rom), 4)]
        bus = WordBus(profile)
        commits, halt = run(words, bus, max_steps=200000)
        try:
            predicted = [t for t, _ in timeline(commits, bus.mmio)]
        except ValueError as error:
            yield folder.name, package, None, str(error)
            continue
        yield folder.name, package, predicted, None


def main(run_id):
    out = ROOT / "evidence" / run_id
    out.mkdir()
    profile, lock = load_profile("fv1-asic-core")
    report = {"run_id": run_id, "exit": 1, "evidence_level": "SIM", "target": "fv1-asic-core", "hardware_commit": PIN,
              "purpose": "held-out validation of the O01 timing rules on packages not used to derive them",
              "utc": datetime.now(timezone.utc).isoformat(), "programs": [], "out_of_scope": []}
    try:
        chosen = []
        for name, package, predicted, reason in candidates(profile, lock):
            if predicted is None:
                report["out_of_scope"].append({"archive": name, "package_sha256": package, "reason": reason})
            else:
                chosen.append((name, package, predicted))
        if not chosen:
            raise ValueError("no held-out package is inside the model scope")
        # Re-use the O01 bench unchanged; only the archive lookup is widened to full run names.
        o01_rtl.archive = lambda run: ROOT / "evidence" / run
        o01_rtl.RUNS = tuple(name for name, _, _ in chosen)
        raw = out / "xsim"
        raw.mkdir()
        with tempfile.TemporaryDirectory(dir=ROOT) as tmp:
            o01_rtl.simulate(raw, Path(tmp), run_clks=2 * max(p[-1] for _, _, p in chosen) + 20000)
        rows = []
        for name, package, predicted in chosen:
            log = (raw / (name + ".log")).read_text()
            entry = {"archive": name, "package_sha256": package, "xsim_sha256": digest(raw / (name + ".log")),
                     "boots": []}
            for boot in (0, 1):
                starts = re.findall(rf"^O01_FETCH {boot} (\d+)$", log, re.M)
                actual = [int(t) - int(starts[0]) + 1 for t in
                          re.findall(rf"^FV_PROFILE_EVENT {boot} (\d+) RETIRE$", log, re.M)] if len(starts) == 1 else []
                errors = [p - a for p, a in zip(predicted, actual)]
                same_count = len(actual) == len(predicted)
                mismatched = sum(e != 0 for e in errors) + (0 if same_count else 1)
                entry["boots"].append({"boot": boot, "retirements_rtl": len(actual), "retirements_predicted": len(predicted),
                                       "last_predicted": predicted[-1], "last_rtl": actual[-1] if actual else None,
                                       "mismatched_edges": mismatched,
                                       "max_abs_edge_delta": max(map(abs, errors)) if errors else None})
                rows.append([name, boot, predicted[-1], actual[-1] if actual else "", len(predicted), len(actual),
                             mismatched, max(map(abs, errors)) if errors else ""])
            report["programs"].append(entry)
        with (out / "holdout.csv").open("x", newline="") as stream:
            writer = csv.writer(stream, lineterminator="\n")
            writer.writerow(["program", "boot", "last_predicted", "last_rtl", "retire_predicted", "retire_rtl",
                             "mismatched_edges", "max_abs_edge_delta"])
            writer.writerows(rows)
        report["exit"] = int(any(row[6] for row in rows))
    except Exception as error:
        report["error"] = str(error)
        raise
    finally:
        report["code_sha256"] = {p: digest(ROOT / p) for p in (
            "packages/fault-sim/v1_cycles.py", "tests/o01_rtl.py", "tests/o01_holdout.py")}
        report["files_sha256"] = {p.relative_to(out).as_posix(): digest(p) for p in sorted(out.rglob("*")) if p.is_file()}
        (out / "receipt.json").write_text(json.dumps(report, indent=2) + "\n", encoding="ascii")
    return report["exit"]


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
