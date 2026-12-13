"""Compare predictions with archived markers and fresh RTL retirement edges."""
import csv
import json
import re
import subprocess
import sys

from o01_rtl import ROOT, PIN, RUNS, archive, digest

sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "packages/fault-sdk"))
sys.path.insert(0, str(ROOT / "packages/fault-sim"))
from fv import load_profile
from firmware import inspect
from core import run
from soc import WordBus
from v1_cycles import timeline, FROZEN


def require(condition, message):
    if not condition:
        raise ValueError(message)


def windows(log, boot):
    marks = re.findall(rf"^FV_TIMING {boot} (\d+) (\d+)$", log, re.M)
    require(marks and [m for m, _ in marks] == ["1", "2"] * (len(marks)//2), "bad markers")
    return [int(b) - int(a) for (_, a), (_, b) in zip(marks[::2], marks[1::2])]


def compare(key, raw):
    src = archive(key)
    receipt = json.loads((src / "receipt.json").read_bytes())
    profile, lock = load_profile("fv1-asic-core")
    require(receipt["exit"] == 0 and receipt["hardware_commit"] == PIN
            and receipt["contract_sha256"] == lock["contract_sha256"], "archive identity")
    pkg = src / "app/firmware.fvp"
    require(digest(pkg) == receipt["package_sha256"] in FROZEN, "package identity")
    _, rom = inspect(pkg.read_bytes(), profile, lock)
    packet = bytes.fromhex((src / "app/rtl/packet.hex").read_text())
    require(packet[6:-4] == rom, "UART image mismatch")
    old = src / "app/rtl/xsim.stdout"
    require(digest(old) == receipt["files_sha256"]["app/rtl/xsim.stdout"], "archive log hash")
    fresh = raw / (key + ".log")
    log = fresh.read_text()
    require("FV_SOC_DONE" in log and "FV_SOC_DONE" in old.read_text(), "incomplete simulation")
    words = [int.from_bytes(rom[i:i+4], "little") for i in range(0, len(rom), 4)]
    bus = WordBus(profile)
    commits, halt = run(words, bus, max_steps=20000)
    predicted = [t for t, _ in timeline(commits, bus.mmio)]
    cli = json.loads(subprocess.check_output([
        sys.executable, "-B", "fv.py", "sim", "run", str(pkg), "--target", profile["id"],
        "--max-steps", "20000", "--cycles", "accurate"], cwd=ROOT))["timing"]
    require(cli["model"] == "accurate" and cli["cycles"] == predicted[-1], "CLI disagreement")
    rows = []
    for boot in (0, 1):
        starts = re.findall(rf"^O01_FETCH {boot} (\d+)$", log, re.M)
        require(len(starts) == 1, "first fetch")
        actual = [int(t) - int(starts[0]) + 1 for t in
                  re.findall(rf"^FV_PROFILE_EVENT {boot} (\d+) RETIRE$", log, re.M)]
        require(len(predicted) == len(actual) and halt == (9, 56, 0)
                and f"FV_FINAL {boot} 00001205 00000038 00000000 7 {len(actual)}" in log,
                "retirement count or terminal mismatch")
        errors = [p-a for p, a in zip(predicted, actual)]
        measured = windows(old.read_text(), boot)
        require(measured == receipt["kernel_cycles"] == windows(log, boot), "archive disagreement")
        rows.append([key, boot, "through_last_retire", predicted[-1], actual[-1], errors[-1],
                     len(actual), sum(e != 0 for e in errors), max(map(abs, errors))])
        for i, (p, a) in enumerate(zip(cli["gpio_1_to_2_cycles"], measured, strict=True)):
            rows.append([key, boot, f"gpio_{i}", p, a, p-a, "", "", ""])
    return rows, {"archive": src.name, "receipt_sha256": digest(src / "receipt.json"),
                  "package_sha256": digest(pkg), "xsim_sha256": digest(fresh)}


def main(raw, out):
    out.mkdir()
    results = {"run_id": out.name, "target": "fv1-asic-core", "hardware_commit": PIN,
               "raw": raw.name, "evidence_level": "SIM", "programs": []}
    try:
        rows = []
        for key in RUNS:
            data, provenance = compare(key, raw)
            rows.extend(data)
            results["programs"].append(provenance)
        with (out / "comparison.csv").open("x", newline="") as stream:
            writer = csv.writer(stream, lineterminator="\n")
            writer.writerow(["program", "boot", "interval", "predicted", "rtl", "delta",
                             "retirements", "mismatched_edges", "max_abs_edge_delta"])
            writer.writerows(rows)
        results["exit"] = int(any(row[5] or row[7] for row in rows))
        return results["exit"]
    except Exception as exc:
        results.update(exit=1, error=str(exc))
        raise
    finally:
        results["files_sha256"] = {p.name: digest(p) for p in out.iterdir()}
        results["sources_sha256"] = digest(raw / "sources.json")
        results["code_sha256"] = {p: digest(ROOT / p) for p in (
            "fv.py", "packages/fault-sim/v1_cycles.py", "tests/o01_compare.py", "tests/o01_rtl.py")}
        (out / "receipt.json").write_text(json.dumps(results, indent=2) + "\n", encoding="ascii")


if __name__ == "__main__":
    sys.exit(main(ROOT / "evidence" / sys.argv[1], ROOT / "evidence" / sys.argv[2]))
