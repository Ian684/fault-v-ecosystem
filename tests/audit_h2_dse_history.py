"""Reconcile the H2 physical-design DSE history (hardware G9_ROUTING_HANDOVER.md, "History (all runs kept)") with raw logs.

Each claim in the history table is checked two ways: its token must appear in that table row at the pinned hardware
commit, and the value must be recomputed from the raw OpenROAD/LibreLane log in the WSL ppa tree
(tests/h2_dse_wsl.py: DRT violation series, ERROR codes, stop/kill markers, sha256 of every log). DRT positions count
from 0 = the initial detailed route; a killed run is also checked at its in-progress count. Mismatches are reported as findings, not hidden; the run fails only if a log is
missing, a claim token is not in the table, or a control is not detected. k5r (the sign-off lead) is covered by
tests/audit_g9_signoff.py and is not repeated here.
Usage: python -B tests/audit_h2_dse_history.py
"""
import copy
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
HW = "E:/Codex/Fault_V2_Diamond/fault-v"
COMMIT = "dd950df"   # history table as corrected by the hardware after ADR 0036 (first run at ce62832 kept)
DOC = "v2/asic/h2/G9_ROUTING_HANDOVER.md"
PPA = "/home/anton/fv2_asic/ppa/h2"
LOGS = ("p860x590/logs/route.log", "p860x590/eco/r2.log", "p860x590k/logs/place.log", "p860x590k2/logs/route.log",
        "p860x590k3_aborted/logs/route.log", "p860x590k3_aborted/logs/floorplan.log", "p860x590k4/logs/route.log",
        "p860x590k4/eco/r1.log", "p860x590k4/eco/r2.log", "p860x590k4g/logs/route.log", "p860x590k5/logs/route.log",
        "p860x590k5/KILLED_BY_REBOOT.txt", "p860x590k5a/logs/route.log", "p860x590k5a/STOPPED.txt",
        "p860x590k5/eco/r1.log", "p860x590k5/eco/r2.log", "p860x590k5/eco/r4.log", "p860x590k6/eco/r1.log",
        "p860x590k5/eco/r5.log", "p860x590k5/eco/r6.exit.note", "p860x590k5j/logs/route.log", "p860x590k5j/eco/r1.log",
        "p860x590k5j/eco/r1.killed.txt", "p860x590k5j/eco/r2.log", "p860x590k5j/eco/r2.stopped.txt")


def sha(data):
    return hashlib.sha256(data).hexdigest()


def wsl_scan():
    env = dict(os.environ, MSYS_NO_PATHCONV="1")
    out = subprocess.check_output(["wsl", "-d", "Ubuntu-D", "-u", "anton", "--exec", "python3",
                                   "/mnt/e/Codex/fault-v-ecosystem/tests/h2_dse_wsl.py", PPA, *LOGS], env=env, timeout=900)
    return json.loads(out)


def table_rows(doc):
    """History table rows keyed by their first cell."""
    text = doc.split("## History (all runs kept)", 1)[1]
    rows = {}
    for line in text.splitlines():
        if line.startswith("| ") and not line.startswith("| impl") and not line.startswith("|---"):
            cells = [c.strip() for c in line.strip("|").split("|")]
            rows[cells[0]] = " | ".join(cells)
        elif rows and not line.startswith("|"):
            break
    return rows


def series(s, log):
    return [v for _, v in s[log]["drt"]]


def plateau(values, n=3):
    return len(values) >= n and len(set(values[-n:])) == 1


def claims(s):
    """(row, token in the table, description, observed value, match) for every checked claim."""
    k5 = series(s, "p860x590k5/logs/route.log")
    zero = k5.index(0) if 0 in k5 else None
    k5j = series(s, "p860x590k5j/logs/route.log")
    out = [
        ("p860x590", "DRT 160 plateau", "route last value, plateau", series(s, "p860x590/logs/route.log")[-1],
         series(s, "p860x590/logs/route.log")[-1] == 160 and plateau(series(s, "p860x590/logs/route.log"))),
        ("p860x590", "ECO 93", "eco r2 last value", series(s, "p860x590/eco/r2.log")[-1],
         series(s, "p860x590/eco/r2.log")[-1] == 93),
        ("k (dbBlockage after anchoring)", "DPL-0033", "place.log ERROR codes", s["p860x590k/logs/place.log"]["errors"],
         "DPL-0033" in s["p860x590k/logs/place.log"]["errors"]),
        ("k2, k3", "229", "k2 route last value, plateau", series(s, "p860x590k2/logs/route.log")[-1],
         series(s, "p860x590k2/logs/route.log")[-1] == 229 and plateau(series(s, "p860x590k2/logs/route.log"))),
        ("k2, k3", "aborted", "k3 has a floorplan log and no route log",
         [s["p860x590k3_aborted/logs/floorplan.log"] is not None, s["p860x590k3_aborted/logs/route.log"] is None],
         s["p860x590k3_aborted/logs/floorplan.log"] is not None and s["p860x590k3_aborted/logs/route.log"] is None),
        ("k4", "26 at iter 36", "route value at position 36 and last",
         series(s, "p860x590k4/logs/route.log")[36:] if len(series(s, "p860x590k4/logs/route.log")) > 36 else None,
         series(s, "p860x590k4/logs/route.log")[36:] == [26]),
        ("k4", "1,108", "eco r1 last value", series(s, "p860x590k4/eco/r1.log")[-1],
         series(s, "p860x590k4/eco/r1.log")[-1] == 1108),
        ("k4", "~240", "eco r2 last value within 5%", series(s, "p860x590k4/eco/r2.log")[-1],
         abs(series(s, "p860x590k4/eco/r2.log")[-1] - 240) <= 12),
        ("k4g", "GRT-0116", "route.log ERROR codes", s["p860x590k4g/logs/route.log"]["errors"],
         "GRT-0116" in s["p860x590k4g/logs/route.log"]["errors"]),
        ("k5", "DRT 0 at iter 32", "first zero position", zero, zero == 32),
        ("k5", "162,044", "first value after the zero (antenna-loop restart)",
         k5[zero + 1] if zero is not None and zero + 1 < len(k5) else None,
         zero is not None and zero + 1 < len(k5) and k5[zero + 1] == 162044),
        ("k5", "2,226 -> 2,144 -> 3,981", "last three completed values", k5[-3:], k5[-3:] == [2226, 2144, 3981]),
        ("k5", "40% (3,981)", "in-progress pass at the kill", s["p860x590k5/logs/route.log"]["in_progress"],
         s["p860x590k5/logs/route.log"]["in_progress"] == [40, 3981]),
        ("k5a", "36,369 at iter 10", "value at position 10; stop marker",
         series(s, "p860x590k5a/logs/route.log")[10],
         series(s, "p860x590k5a/logs/route.log")[10] == 36369 and s["p860x590k5a/STOPPED.txt"] is not None),
        ("k5 eco r1-r2", "last completed iteration 1,487", "eco r1 last completed value",
         series(s, "p860x590k5/eco/r1.log")[-1], series(s, "p860x590k5/eco/r1.log")[-1] == 1487),
        ("k5 eco r1-r2", "40% with 1,483", "eco r1 in-progress pass at the kill", s["p860x590k5/eco/r1.log"]["in_progress"],
         s["p860x590k5/eco/r1.log"]["in_progress"] == [40, 1483]),
        ("k5 eco r1-r2", "1,469 plateau", "eco r2 last value, plateau", series(s, "p860x590k5/eco/r2.log")[-1],
         series(s, "p860x590k5/eco/r2.log")[-1] == 1469 and plateau(series(s, "p860x590k5/eco/r2.log"), 2)),
        ("k5 eco r3-r4", "3,199 plateau", "eco r4 last value, plateau", series(s, "p860x590k5/eco/r4.log")[-1],
         series(s, "p860x590k5/eco/r4.log")[-1] == 3199 and plateau(series(s, "p860x590k5/eco/r4.log"), 2)),
        ("k6", "187 plateau at iter 50", "eco r1 last value, plateau, number of passes",
         [series(s, "p860x590k6/eco/r1.log")[-1], len(series(s, "p860x590k6/eco/r1.log"))],
         series(s, "p860x590k6/eco/r1.log")[-1] == 187 and plateau(series(s, "p860x590k6/eco/r1.log"))
         and len(series(s, "p860x590k6/eco/r1.log")) == 50),
        ("k5 eco r5", "DRT-1231", "eco r5 ERROR codes", s["p860x590k5/eco/r5.log"]["errors"],
         "DRT-1231" in s["p860x590k5/eco/r5.log"]["errors"]),
        ("k5 eco r6", "stopped by hand", "stop note", (s["p860x590k5/eco/r6.exit.note"] or {}).get("text"),
         "stopped by hand" in (s["p860x590k5/eco/r6.exit.note"] or {}).get("text", "")),
        ("k5j", "DRT 0 at iter 51", "final value and number of passes", [k5j[-1], len(k5j)],
         k5j[-1] == 0 and len(k5j) == 51),
    ]
    return out


def check(s, rows):
    """Raises ValueError for a missing log or a claim token absent from its table row; returns the claim table."""
    missing = [k for k in LOGS if s.get(k) is None and k != "p860x590k3_aborted/logs/route.log"]
    if missing:
        raise ValueError(f"missing raw logs: {missing}")
    result = []
    for row, token, what, observed, match in claims(s):
        if row not in rows or token not in rows[row]:
            raise ValueError(f"claim {token!r} not in history row {row!r}")
        result.append({"row": row, "claim": token, "check": what, "observed": observed, "match": bool(match)})
    # Later prose in the same document (k5j eco rounds) is checked against the raw logs too.
    k5j_r1 = series(s, "p860x590k5j/eco/r1.log")[-1]
    k5j_r2 = series(s, "p860x590k5j/eco/r2.log")[-1]
    result.append({"row": "k5j eco r1 (2026-12-12 note)", "claim": "387 DRC violations", "check": "eco r1 last value",
                   "observed": k5j_r1, "match": k5j_r1 == 387 and s["p860x590k5j/eco/r1.killed.txt"] is not None})
    result.append({"row": "k5j eco r2 (2026-12-12 later)", "claim": "last DRT count 3,498", "check": "eco r2 last value",
                   "observed": k5j_r2, "match": k5j_r2 == 3498 and s["p860x590k5j/eco/r2.stopped.txt"] is not None})
    return result


def main():
    run = datetime.now(timezone.utc).strftime("k8-h2-dse-history-%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    out = ROOT / "evidence" / run
    out.mkdir()
    report = {"run_id": run, "exit": 1, "upstream_commit": subprocess.check_output(
                  ["git", "-C", HW, "rev-parse", COMMIT]).decode().strip(),
              "evidence_level": "ROUTE_HISTORY (raw tool logs of kept and failed DSE runs)",
              "scope": "H2 physical-design DSE history table reconciled with raw logs; k5r covered by the G9 sign-off audit",
              "software_sha256": {p: sha((ROOT / p).read_bytes()) for p in
                                  ("tests/audit_h2_dse_history.py", "tests/h2_dse_wsl.py")}}
    try:
        doc = subprocess.check_output(["git", "-C", HW, "show", f"{COMMIT}:{DOC}"]).decode()
        rows, s = table_rows(doc), wsl_scan()
        result = check(s, rows)
        controls = {}
        for label, mutate, expect in (
                ("k5 zero moved", lambda a, r: a["p860x590k5/logs/route.log"]["drt"].__setitem__(32, [25, 7]), "k5"),
                ("k4 last value changed", lambda a, r: a["p860x590k4/logs/route.log"]["drt"][-1].__setitem__(1, 27), "k4"),
                ("error code removed", lambda a, r: a["p860x590k4g/logs/route.log"].__setitem__("errors", []), "k4g"),
                ("k5j pass added", lambda a, r: a["p860x590k5j/logs/route.log"]["drt"].append([50, 0]), "k5j")):
            a, r = copy.deepcopy(s), copy.deepcopy(rows)
            mutate(a, r)
            changed = check(a, r)
            controls[label] = any(x["row"] == expect and x["match"] is False and y["match"] is True
                                  for x, y in zip(changed, result))
        for label, mutate in (("missing log", lambda a, r: a.__setitem__("p860x590k6/eco/r1.log", None)),
                              ("claim not in table", lambda a, r: r.__setitem__("k4g", "k4g | GRT_MACRO_EXTENSION 2 | ok"))):
            a, r = copy.deepcopy(s), copy.deepcopy(rows)
            mutate(a, r)
            try:
                check(a, r)
                controls[label] = False
            except ValueError:
                controls[label] = True
        findings = [x for x in result if not x["match"]]
        report.update(claims=result, findings=findings, controls=controls, history_rows=rows,
                      logs={k: (None if v is None else {"sha256": v["sha256"], "drt_passes": len(v.get("drt", [])),
                                                        "errors": v.get("errors")}) for k, v in s.items()})
        if not all(controls.values()):
            raise ValueError(f"ineffective control: {controls}")
        report["exit"] = 0
    except (OSError, ValueError, KeyError, IndexError, subprocess.SubprocessError, json.JSONDecodeError) as error:
        report["error"] = f"{type(error).__name__}: {error}"
    (out / "audit.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    report["files_sha256"] = {"audit.json": sha((out / "audit.json").read_bytes())}
    (out / "receipt.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(run, report["exit"], report.get("error", ""), f"findings={len(report.get('findings', []))}")
    return report["exit"]


if __name__ == "__main__":
    sys.exit(main())
