"""2.0 debug path: `fv v2 debug` scripts on SDK-built 2.0 firmware in FaultSim, with expected values and rejections.

The firmware is the 2.0 example (Zmmul, custom-0, DMEM constants, stream I/O). Expected values come from the
ELF symbol table, the image words and plain Python arithmetic, not from the debugger. Each script runs through
the real CLI; rejection controls must fail closed. The debug target is FaultSim (no physical single-step).
"""
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import sys
from uuid import uuid4

from run_rtl import ROOT, sha

FV = [sys.executable, "-B", str(ROOT / "fv.py")]
TARGET_ID = sys.argv[sys.argv.index("--target") + 1] if "--target" in sys.argv else "fv2-pynq-k4_75"
TARGET = ["--target", TARGET_ID]
STAGED = [*TARGET, "--allow-staged-target"]
INPUTS = [3, 5, 0xFFFFFFFF, 0x80000000]
SALT = (0x243F6A88, 0x85A308D3, 0x13198A2E, 0x03707344)


def cli(argv, cwd):
    proc = subprocess.run([*FV, *argv], cwd=cwd, capture_output=True, timeout=600)
    return proc.returncode, proc.stdout.decode(errors="replace"), proc.stderr.decode(errors="replace")


def main():
    run_id = datetime.now(timezone.utc).strftime("k7-v2-debug-%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    evidence, scratch = ROOT / "evidence" / run_id, ROOT / ".tooling" / run_id
    evidence.mkdir()
    scratch.mkdir()
    report = {"run_id": run_id, "exit": 1, "evidence_level": "SIM", "target": TARGET_ID,
              "debug_target": "faultsim", "scenarios": {}, "rejections": {}}
    try:
        sys.path.insert(0, str(ROOT))
        from fv import CONTRACTS, read_json, verify_v2_targets
        entry = next(item for item in read_json((CONTRACTS / "target.lock.json").read_bytes())["v2_targets"]
                     if item["id"] == TARGET_ID)
        report.update(hardware_commit=entry["hardware_commit"], contract_sha256=entry["contract_sha256"],
                      target_status=verify_v2_targets(None)[TARGET_ID]["status"])
        image_dir = scratch / "image"
        code, out, err = cli(["v2", "build", str(ROOT / "examples/v2-zmmul/main.c"), "--output-dir",
                              str(image_dir), *STAGED], scratch)
        if code:
            raise ValueError(f"build failed: {err[-400:]}")
        (scratch / "input.hex").write_text("".join(f"{w:08x}\n" for w in INPUTS), encoding="ascii")
        symbols = {fields[2]: int(fields[0], 16) for fields in
                   (line.split() for line in (image_dir / "symbols.stdout").read_text(encoding="utf-8").splitlines())
                   if len(fields) == 3}
        imem = (image_dir / "imem.bin").read_bytes()
        words = [int.from_bytes(imem[i:i + 4], "little") for i in range(0, len(imem), 4)]
        mul = next(4 * i for i, w in enumerate(words) if w & 0x7F == 0x33 and w >> 25 == 1 and (w >> 12) & 7 == 0)
        counter, salt = symbols["fv2_example_counter"], symbols["salt"]
        main_pc = symbols["main"]

        def script(name, commands, check, *, inputs=True, staged=True):
            path = scratch / f"{name}.json"
            path.write_text(json.dumps(commands), encoding="ascii")
            argv = ["v2", "debug", str(image_dir), str(path), *(STAGED if staged else TARGET)]
            if inputs:
                argv += ["--input", str(scratch / "input.hex")]
            code, out, err = cli(argv, scratch)
            (scratch / f"{name}.stdout").write_text(out, encoding="utf-8")
            (scratch / f"{name}.stderr").write_text(err, encoding="utf-8")
            results = json.loads(out)["results"] if code == 0 and out.strip() else None
            verdict = check(results, code, err)
            (report["scenarios"] if results is not None else report["rejections"])[name] = {
                "exit": code, "verdict": "PASS" if verdict else "FAIL", "detail": (err.strip()[-200:] or None)}
            return verdict

        def reg(results, index):
            return results[index]["registers"]

        checks = [
            script("break_main", [{"op": "break", "address": "main"}, {"op": "run"}, {"op": "registers"}],
                   lambda r, c, e: r[1]["reason"] == "breakpoint" and r[1]["pc"] == main_pc
                   and reg(r, 2)[2] == symbols["__stack_top"]),
            script("disassemble_matches_image", [{"op": "disassemble", "address": main_pc, "count": 8}],
                   lambda r, c, e: [i["word"] for i in r[0]["instructions"]]
                   == words[main_pc // 4:main_pc // 4 + 8] and all(i["from_listing"] for i in r[0]["instructions"])),
            script("zmmul_single_step", [{"op": "break", "address": mul}, {"op": "run"}, {"op": "registers"},
                                         {"op": "step"}, {"op": "history"}],
                   lambda r, c, e: r[1]["pc"] == mul and r[4]["commits"][-1]["pc"] == mul
                   and r[4]["commits"][-1]["value"] == (reg(r, 2)[(words[mul // 4] >> 15) & 31]
                                                        * reg(r, 2)[(words[mul // 4] >> 20) & 31]) & 0xFFFFFFFF),
            script("watch_dmem_read", [{"op": "watch", "address": counter, "size": 4, "kind": "read"},
                                       {"op": "run", "limit": 100000}],
                   lambda r, c, e: r[1]["reason"] == "watchpoint" and r[1]["access"]["address"] == counter
                   and r[1]["access"]["value"] == 7),
            script("dmem_constants", [{"op": "memory", "address": salt, "size": 16}],
                   lambda r, c, e: r[0]["bytes"] == list(b"".join(v.to_bytes(4, "little") for v in SALT))),
            script("run_to_halt", [{"op": "run", "limit": 100000}, {"op": "history"}],
                   lambda r, c, e: r[0]["reason"] == "halt" and r[0]["halt"][0] == 9 and len(r[1]["commits"]) == 64),
            script("reset_and_step", [{"op": "run", "limit": 50}, {"op": "reset"}, {"op": "step"}],
                   lambda r, c, e: r[1]["pc"] == symbols["_start"] and r[2]["pc"] == symbols["_start"] + 4),
            script("empty_input_faults", [{"op": "run", "limit": 100000}],
                   lambda r, c, e: r[0]["reason"] == "halt" and r[0]["halt"][2] == 0x20002000, inputs=False),
            script("regions_from_manifest", [{"op": "regions"}],
                   lambda r, c, e: r[0]["regions"]["sequencer_mmio"] == ["0x20001000", 4096]),
            script("reject_sequencer_memory", [{"op": "memory", "address": 0x20001000, "size": 4}],
                   lambda r, c, e: c != 0 and "SRAM" in e),
            script("reject_watch_outside_sram", [{"op": "watch", "address": 0x20002000, "size": 4}],
                   lambda r, c, e: c != 0 and "SRAM" in e),
            script("reject_break_outside_code", [{"op": "break", "address": counter}],
                   lambda r, c, e: c != 0 and "instruction image" in e),
            # ADR 0025: an ACTIVE target needs no opt-in flag; a staged one (ADR 0041) must refuse without it.
            script("active_without_flag", [{"op": "regions"}],
                   lambda r, c, e: c == 0 and r[0]["regions"]["sequencer_mmio"] == ["0x20001000", 4096], staged=False)
            if report["target_status"] == "ACTIVE" else
            script("staged_without_flag", [{"op": "regions"}],
                   lambda r, c, e: c != 0 and "UNSUPPORTED_TARGET" in e and "APPROVED_STAGED" in e, staged=False),
        ]
        tampered = scratch / "tampered"
        tampered.mkdir()
        for path in image_dir.iterdir():
            (tampered / path.name).write_bytes(path.read_bytes())
        meta = json.loads((tampered / "image.json").read_text(encoding="utf-8"))
        meta["contract_sha256"] = "0" * 64
        (tampered / "image.json").write_text(json.dumps(meta), encoding="ascii")
        code, out, err = cli(["v2", "debug", str(tampered), str(scratch / "regions_from_manifest.json"), *STAGED],
                             scratch)
        report["rejections"]["reject_abi_mismatch"] = {"exit": code, "detail": err.strip()[-200:],
                                                       "verdict": "PASS" if code and "ABI_MISMATCH" in err else "FAIL"}
        checks.append(code != 0 and "ABI_MISMATCH" in err)
        report["image_sha256"] = {name: sha((image_dir / name).read_bytes()) for name in ("imem.bin", "load.hex")}
        if not all(checks):
            raise ValueError("a debug scenario or rejection control failed")
        report["exit"] = 0
    except (OSError, ValueError, KeyError, StopIteration, TypeError, IndexError) as error:
        report["error"] = f"{type(error).__name__}: {error}"
    for path in scratch.iterdir():
        if path.is_file():
            (evidence / path.name).write_bytes(path.read_bytes())
    report["files_sha256"] = {path.name: sha(path.read_bytes()) for path in sorted(evidence.iterdir())}
    (evidence / "receipt.json").write_text(json.dumps(report, indent=2) + "\n", encoding="ascii", newline="\n")
    print(json.dumps({key: report[key] for key in ("run_id", "exit", "error") if key in report}))
    return report["exit"]


if __name__ == "__main__":
    raise SystemExit(main())
