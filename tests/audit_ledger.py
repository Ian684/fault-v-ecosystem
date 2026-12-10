"""Verify the local matrix and its collected evidence against the frozen spec."""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fv import ROOT, read_json, sha

sys.path.insert(0, str(ROOT / "packages/fault-lab"))
from release_check import audit, ledger_rows, locked_requirements


def main():
    cli = argparse.ArgumentParser()
    cli.add_argument("--spec", type=Path, required=True)
    args = cli.parse_args()
    frozen = read_json((ROOT / "contracts/specs.lock.json").read_bytes())
    raw = args.spec.read_bytes()
    if sha(raw) != frozen["Fault-V_Ecosystem_Codex_Development_Spec.md"]:
        raise ValueError("specification hash mismatch")
    rows = ledger_rows(ROOT / "docs/acceptance/ACCEPTANCE.csv", locked_requirements(raw))
    result, _ = audit(rows, ROOT / "evidence", sha, read_json)
    print(json.dumps(result, indent=2))
    return 1 if result.get("missing_raw_evidence") else 0


if __name__ == "__main__":
    raise SystemExit(main())
