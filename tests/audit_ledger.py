"""Verify current local gate evidence; final release checks are tracked by REL03."""
import argparse
import csv
from collections import Counter
import json
from pathlib import Path
import re
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from fv import ROOT, sha


def verified_receipt(run_id, digest):
    if not re.fullmatch(r"[A-Za-z0-9-]+",run_id):
        raise ValueError(f"invalid evidence ID: {run_id}")
    folder = ROOT/"evidence"/run_id
    raw = (folder/"receipt.json").read_bytes()
    if sha(raw) != digest:
        raise ValueError(f"receipt hash mismatch: {run_id}")
    receipt = json.loads(raw)
    if receipt["run_id"] != run_id:
        raise ValueError(f"incorrect run ID: {run_id}")
    for key in ("files_sha256","logs_sha256"):
        for file, expected in receipt.get(key,{}).items():
            candidate = (folder/file).resolve()
            if not candidate.is_relative_to(folder.resolve()) or sha(candidate.read_bytes()) != expected:
                raise ValueError(f"artifact mismatch: {run_id}/{file}")
    return receipt


def main():
    cli=argparse.ArgumentParser()
    cli.add_argument("--spec",type=Path,required=True)
    args=cli.parse_args()
    frozen=json.loads((ROOT/"contracts/specs.lock.json").read_bytes())
    if sha(args.spec.read_bytes()) != frozen["Fault-V_Ecosystem_Codex_Development_Spec.md"]:
        raise ValueError("specification hash mismatch")
    with (ROOT/"docs/acceptance/ACCEPTANCE.csv").open(encoding="utf-8",newline="") as stream:
        actual=list(csv.DictReader(stream))
    text=args.spec.read_text(encoding="utf-8").split("### 16.1",1)[1].split("### 16.3",1)[0]
    expected={}
    for line in text.splitlines():
        cells=[s.strip() for s in line.strip().strip("|").split("|")]
        if not re.fullmatch(r"(?:[A-Z]{2,3}|O)\d\d",cells[0]):
            continue
        ident=cells[0]
        optional=bool(re.fullmatch(r"O\d\d",ident))
        expected[ident]=("O" if optional else "E","OPTIONAL" if optional else cells[1],cells[-2],cells[-1])
    actual_items={row["id"]:(row["tier"],row["gate"],row["module"],row["pass_condition"]) for row in actual}
    if len(actual) != len(actual_items) or actual_items != expected:
        raise ValueError("acceptance matrix differs from the locked specification")
    checked={}
    states=Counter()
    for row in actual:
        state=row["status"]
        allowed={"PASS","PARTIAL","NOT_RUN","BLOCKED","STALE","FAIL"}
        if row["tier"]=="O":
            allowed.add("REJECTED_OPTIONAL")
        if state not in allowed:
            raise ValueError(f"invalid status for {row['id']}")
        states[(row["tier"],state)]+=1
        if state not in {"PASS","PARTIAL"}:
            continue
        ids=row["evidence_ids"].split()
        hashes=row["artifact_hashes"].split()
        if not ids or len(ids) != len(hashes) or not row["command"] or not row["reviewer"]:
            raise ValueError(f"insufficient evidence for {row['id']}")
        for ident,digest in zip(ids,hashes):
            key=(ident,digest)
            if key not in checked:
                checked[key]=verified_receipt(ident,digest)
    result={tier:{state:n for (t,state),n in sorted(states.items()) if t==tier} for tier in ("E","O")}
    print(json.dumps({"rows":len(actual),"evidence_receipts_verified":len(checked),"status_counts":result},indent=2))


if __name__=="__main__":
    main()
