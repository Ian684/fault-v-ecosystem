"""Plan and run a local FPGA synthesis sweep with scoped Pareto comparison."""
from datetime import datetime, timezone
import json
from math import isfinite
from pathlib import Path
import re
import subprocess
import sys
from uuid import uuid4

PICO = "ef203c2b0a3fb793280f5114941416c425c5b461"
VARIANTS = {"balanced", "barrel", "two-cycle-alu"}
METRICS = {"lut_count": "LUT", "setup_slack_ns": "ns"}
GROUP = "picorv32:xc7z020clg400-1:20ns:core-only"
READ_SCRIPTS = ("fv.py", "tests/run_external_synth.py", "tests/run_external_cores.py",
                "tests/run_external_heads.py", "tests/run_rtl.py", "packages/fault-lab/sweep.py")


def finite(value):
    return type(value) in (int, float) and isfinite(value)


def manifest(value):
    keys = {"schema", "executor", "variants", "timeout_seconds", "objectives", "constraints"}
    if (not isinstance(value, dict) or set(value) != keys or value["schema"] != "fault-v-sweep/1"
            or value["executor"] != "vivado-picorv32"):
        raise ValueError("unsupported sweep manifest")
    variants = value["variants"]
    if (not isinstance(variants, list) or not variants or not all(isinstance(name, str) for name in variants)
            or set(variants) - VARIANTS or len(variants) != len(set(variants))):
        raise ValueError("invalid or duplicate PicoRV32 variant")
    timeout = value["timeout_seconds"]
    if type(timeout) is not int or not 1 <= timeout <= 1800:
        raise ValueError("timeout_seconds must be an integer between 1 and 1800")
    for name, allowed in (("objectives", {"min", "max"}), ("constraints", {"min", "max"})):
        spec = value[name]
        if (not isinstance(spec, dict) or set(spec) - METRICS.keys() or (name == "objectives" and not spec)):
            raise ValueError(f"invalid {name}")
        for rule in spec.values():
            if name == "objectives" and rule not in allowed:
                raise ValueError("objective direction must be min or max")
            if name == "constraints" and (not isinstance(rule, dict) or not rule or set(rule) - allowed
                                          or not all(finite(bound) for bound in rule.values())
                                          or rule.get("min", -float("inf")) > rule.get("max", float("inf"))):
                raise ValueError("invalid metric bounds")
    return value


def dominates(left, right):
    return all(a <= b for a, b in zip(left, right, strict=True)) and left != right


def frontier(rows, objectives, constraints):
    groups = {}
    excluded = {}
    ids = set()
    required = objectives.keys() | constraints.keys()
    for row in rows:
        ident = row["id"]
        if ident in ids:
            raise ValueError(f"repeated candidate identity: {ident}")
        ids.add(ident)
        if row["status"] != "PASS":
            excluded[ident] = row["status"]
            continue
        values = row["metrics"]
        if (any(key not in values or not finite(values[key]["value"]) for key in required)
                or any(values[key]["unit"] != METRICS[key] for key in required)):
            excluded[ident] = "MISSING_OR_INCOMPATIBLE_METRIC"
            continue
        if any(not bounds.get("min", -float("inf")) <= values[key]["value"] <= bounds.get("max", float("inf"))
               for key, bounds in constraints.items()):
            excluded[ident] = "INFEASIBLE"
            continue
        pair = (row["group"], row["evidence_level"])
        incumbent = groups.setdefault(pair, [])
        point = tuple(values[key]["value"] * (1 if direction == "min" else -1)
                      for key, direction in objectives.items())
        if not any(dominates(other, point) for _, other in incumbent):
            incumbent[:] = [(name, other) for name, other in incumbent if not dominates(point, other)]
            incumbent.append((ident, point))
    return {"groups": [{"group": group, "evidence_level": level, "ids": sorted(name for name, _ in items)}
                       for (group, level), items in sorted(groups.items())], "excluded": excluded}


def run_sweep(root, spec, vivado, execute, sha, read_json):
    spec = manifest(spec)
    candidate = [{"id": name, "group": GROUP, "evidence_level": "SYNTH", "status": "QUEUED"}
                 for name in spec["variants"]]
    if not execute:
        return {"status": "DRY_RUN", "executor": spec["executor"], "command": "tests/run_external_synth.py",
                "spec": spec, "candidates": candidate}
    if vivado is None:
        raise ValueError("--run requires --vivado")
    from release_check import verified_receipt
    bin_path = vivado.resolve(strict=True)
    launcher = bin_path / ("vivado.bat" if sys.platform == "win32" else "vivado")
    version_raw = subprocess.check_output([str(launcher), "-version"], timeout=25)
    reported = re.search(rb"(?m)^(?:\*+ )?Vivado v([^\r\n]+)", version_raw)
    if not reported:
        raise ValueError("Vivado did not report its version")
    version = reported[1].decode("ascii")
    cores = root / ".tooling/cores"
    source = subprocess.check_output(["git", "-C", str(cores / "picorv32"), "show", PICO + ":picorv32.v"], timeout=20)
    binary = bin_path / "unwrapped" / ("win64.o/vivado.exe" if sys.platform == "win32" else "lnx64.o/vivado")
    common = {"source_commit": PICO, "source_sha256": sha(source), "tool_sha256": sha(launcher.read_bytes()),
              "tool_binary_sha256": sha(binary.read_bytes()) if binary.is_file() else None,
              "python_version": sys.version, "python_executable_sha256": sha(Path(sys.executable).read_bytes()),
              "tool_version_sha256": sha(version_raw), "tool_version": version, "seed": None,
              "scripts_sha256": {name: sha((root / name).read_bytes()) for name in READ_SCRIPTS}}
    run_id = datetime.now(timezone.utc).strftime("k5-sweep-%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    output = root / "evidence" / run_id
    output.mkdir()
    (output / "vivado-version.stdout").write_bytes(version_raw)
    cache = root / ".tooling" / "sweep-cache"
    cache.mkdir(parents=True, exist_ok=True)
    evidence = root / "evidence"
    for row in candidate:
        name = row["id"]
        identity = {**common, "group": GROUP, "variant": name, "timeout_seconds": spec["timeout_seconds"]}
        key = sha(json.dumps(identity, sort_keys=True).encode("utf-8"))
        pointer = cache / f"{key}.json"
        command = [sys.executable, "-B", str(root / "tests/run_external_synth.py"), "--core", "picorv32", "--variant",
                   name, "--timeout", str(spec["timeout_seconds"]), "--vivado", str(bin_path), "--cache", str(cores)]
        row.update(cache_key=key, command=command, cached=False)

        def check(reference):
            receipt = verified_receipt(evidence, reference["id"], reference["sha256"], sha, read_json)
            if (not reference["id"].startswith("k5-external-synth-") or receipt["variant"] != name
                    or receipt["commit"] != PICO or receipt["evidence_level"] != "SYNTH"
                    or (receipt["part"], receipt["period_ns"]) != ("xc7z020clg400-1", 20)
                    or receipt["timeout_seconds"] != spec["timeout_seconds"]
                    or receipt["runner_sha256"] != common["scripts_sha256"]["tests/run_external_synth.py"]):
                raise ValueError("synthesis receipt is outside the requested scope")
            if receipt["exit"] == 0 and (receipt["vivado_version"].split()[0] != version.split()[0]
                    or receipt["rtl_sha256"]["picorv32.v"] != common["source_sha256"]
                    or not {"timing.txt", "vivado.stdout", "utilization.txt"} <= receipt["files_sha256"].keys()):
                raise ValueError("synthesis receipt identity mismatch")
            return receipt

        try:
            entry = read_json(pointer.read_bytes())
            if entry["cache_key"] != key:
                raise ValueError("cached configuration identity mismatch")
            reference = entry["receipt"]
            receipt = check(reference)
            if receipt["exit"] != 0:
                raise ValueError("failed synthesis cannot be reused")
            row["cached"] = True
        except (OSError, ValueError, KeyError, TypeError):
            try:
                proc = subprocess.run(command, cwd=root, capture_output=True, timeout=spec["timeout_seconds"] + 65)
                (output / f"{name}.stdout").write_bytes(proc.stdout)
                (output / f"{name}.stderr").write_bytes(proc.stderr)
                child = read_json(proc.stdout)["run_id"]
                if not re.fullmatch(r"k5-external-synth-\d{8}T\d{6}Z-[0-9a-f]{8}", child):
                    raise ValueError("invalid synthesis run ID")
                reference = {"id": child, "sha256": sha((evidence / child / "receipt.json").read_bytes())}
                receipt = check(reference)
                if proc.returncode != receipt["exit"]:
                    raise ValueError("synthesis process and receipt disagree")
                if proc.returncode == 0:
                    temporary = pointer.with_suffix(f".{run_id}.tmp")
                    temporary.write_text(json.dumps({"cache_key": key, "receipt": reference}), encoding="utf-8")
                    temporary.replace(pointer)
            except subprocess.TimeoutExpired as exc:
                (output / f"{name}.stdout").write_bytes(exc.stdout or b"")
                (output / f"{name}.stderr").write_bytes(exc.stderr or b"")
                row.update(status="TIMED_OUT", metrics={}, error=str(exc))
                continue
            except (OSError, ValueError, KeyError, TypeError) as exc:
                row.update(status="FAILED", metrics={}, error=str(exc))
                continue
        row["receipt"] = reference
        row["status"] = "PASS" if receipt["exit"] == 0 else receipt["failure_status"]
        row["metrics"] = ({key: {"value": receipt[key], "unit": unit} for key, unit in METRICS.items()}
                          if row["status"] == "PASS" else {})
    result = {"run_id": run_id, "status": "FINISHED", "exit": int(any(row["status"] != "PASS" for row in candidate)),
              "spec": spec, "common_identity": common, "candidates": candidate,
              "pareto": frontier(candidate, spec["objectives"], spec["constraints"]),
              "files_sha256": {path.name: sha(path.read_bytes()) for path in output.iterdir()}}
    (output / "receipt.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8", newline="\n")
    return result
