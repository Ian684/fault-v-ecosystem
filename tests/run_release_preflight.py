"""Record rejection controls against copies of collected evidence and the real matrix."""
import argparse
import csv
from datetime import datetime, timezone
import json
from pathlib import Path
import shutil
import subprocess
import sys
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fv import ROOT, read_json, sha

sys.path.insert(0, str(ROOT / "packages/fault-lab"))
from release_check import ledger_rows, locked_requirements, pass_receipt_issue, v2_contract_issue, verified_receipt


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--spec", required=True, type=Path)
    args = cli.parse_args()
    run_id = datetime.now(timezone.utc).strftime("k9-release-preflight-%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    folder = ROOT / "evidence" / run_id
    folder.mkdir()
    command = [sys.executable, "-B", str(ROOT / "fv.py"), "lab", "release-check", "--target",
               "fv1-asic-core", "--spec", str(args.spec)]
    actual = subprocess.run(command, cwd=ROOT, capture_output=True, timeout=300)
    (folder / "preflight.stdout").write_bytes(actual.stdout)
    (folder / "preflight.stderr").write_bytes(actual.stderr)
    report = read_json(actual.stdout)
    blocked = bool(report["blockers"])
    if (actual.returncode != int(blocked) or report["status"] != ("RELEASE_BLOCKED" if blocked else "RELEASE_CANDIDATE")
            or report["blockers"].get("target") not in {None, "APPROVED_V2_CONTRACT_REQUIRED"}
            or report["blockers"].get("board") not in {None, "PHYSICAL_ATTESTATION_REQUIRED",
                                                         "PHYSICAL_ATTESTATION_OUTDATED"}):
        raise ValueError("the live release check contradicts its own blockers")
    wrong_target = subprocess.run([*command[:-4], "--target", "fv2-unregistered", *command[-2:]],
                                  cwd=ROOT, capture_output=True, timeout=300)
    (folder / "unknown-target.stderr").write_bytes(wrong_target.stderr)
    if wrong_target.returncode != 1 or b"unknown release target" not in wrong_target.stderr:
        raise ValueError("unregistered release target was accepted")
    expected = locked_requirements(args.spec.read_bytes())
    rows = ledger_rows(ROOT / "docs/acceptance/ACCEPTANCE.csv", expected)

    rejected = {"unregistered-release-target": "unknown release target"}

    def reject(label, action):
        try:
            action()
        except (OSError, ValueError) as exc:
            rejected[label] = str(exc)
        else:
            raise ValueError(f"accepted a release preflight control: {label}")

    def matrix_control(label, entries):
        path = folder / f"{label}.csv"
        with path.open("w", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=rows[0].keys())
            writer.writeheader()
            writer.writerows(entries)
        reject(label, lambda: ledger_rows(path, expected))

    matrix_control("removed-required-row", rows[1:])
    matrix_control("duplicate-id", [*rows, rows[0]])
    matrix_control("changed-tier", [{**rows[0], "tier": "O"}, *rows[1:]])
    matrix_control("changed-gate", [{**rows[0], "gate": "K9"}, *rows[1:]])
    matrix_control("weakened-condition", [{**rows[0], "pass_condition": "optional"}, *rows[1:]])
    work = ROOT / ".tooling" / run_id
    work.mkdir(parents=True)
    source = "k5-bench-validation-20261204T111802Z-0db3cc88"
    copy = work / source
    shutil.copytree(ROOT / "evidence" / source, copy)
    original = (copy / "receipt.json").read_bytes()
    digest = sha(original)
    genuine = verified_receipt(work, source, digest, sha, read_json)
    reject("receipt-hash", lambda: verified_receipt(work, source, "0" * 64, sha, read_json))
    artifact = copy / "compare.stdout"
    artifact.write_bytes(artifact.read_bytes() + b"changed bytes\n")
    reject("tampered-raw", lambda: verified_receipt(work, source, digest, sha, read_json))
    artifact.unlink()
    reject("missing-raw", lambda: verified_receipt(work, source, digest, sha, read_json))
    candidate = {**genuine, "target": "fv1-asic-core", "hardware_commit": "pinned", "contract_sha256": "expected"}
    locks = {"fv1-asic-core": {"hardware_commit": "pinned", "contract_sha256": "expected"}}
    if pass_receipt_issue(candidate, locks) is not None:
        raise ValueError("verified baseline receipt failed its control")
    board_id = "k8-k4-physical-c-20261207T064802Z-21ba805b"
    board_path = ROOT / "evidence" / board_id / "receipt.json"
    board = verified_receipt(ROOT / "evidence", board_id, sha(board_path.read_bytes()), sha, read_json)
    if pass_receipt_issue(board, locks) is not None:
        raise ValueError("board recovery receipt failed physical provenance validation")
    for label, changes, wanted in (
        ("false-pass-failed-command", {"exit": 1}, "FAILED_RECEIPT"),
        ("false-pass-string-exit", {"exit": "0"}, "FAILED_RECEIPT"),
        ("false-pass-stale-status", {"status": "STALE"}, "UNSUCCESSFUL_RECEIPT"),
        ("false-pass-blocked-status", {"status": "BLOCKED"}, "UNSUCCESSFUL_RECEIPT"),
        ("false-pass-old-pin", {"hardware_commit": "older"}, "STALE_TARGET_RECEIPT"),
        ("false-pass-other-contract", {"contract_sha256": "other"}, "STALE_TARGET_RECEIPT"),
        ("false-pass-unknown-target", {"target": "fv2-unregistered"}, "UNKNOWN_TARGET_RECEIPT"),
        ("false-pass-empty-artifacts", {"files_sha256": {}, "logs_sha256": {}}, "MISSING_RAW_EVIDENCE"),
        ("false-pass-physical-label-only", {"evidence_level": "BOARD_MEASURED"}, "INVALID_PHYSICAL_PROVENANCE"),
    ):
        status = pass_receipt_issue({**candidate, **changes}, locks)
        if status != wanted:
            raise ValueError(f"false PASS control {label} yielded {status!r}, expected {wanted}")
        rejected[label] = status
    for label, changes in (
        ("false-pass-mock-board", {"mock": True}),
        ("false-pass-rtl-as-board", {"execution_scope": "RTL_ONLY"}),
        ("false-pass-board-without-raw", {"files_sha256": {}}),
    ):
        status = pass_receipt_issue({**board, **changes}, locks)
        if status != "INVALID_PHYSICAL_PROVENANCE":
            raise ValueError(f"false physical provenance control {label} yielded {status!r}")
        rejected[label] = status
    lock = read_json((ROOT / "contracts/target.lock.json").read_bytes())
    if lock.get("v2_targets"):
        contracts = work / "contracts"
        contracts.mkdir()
        entry = lock["v2_targets"][0]
        originals = {item["manifest"]: (ROOT / "contracts" / item["manifest"]).read_bytes() for item in lock["v2_targets"]}
        for name, raw in originals.items():
            (contracts / name).write_bytes(raw)
        if v2_contract_issue(contracts, lock, sha, read_json) is not None:
            raise ValueError("the locked 2.0 contract failed its own check")
        # Every locked 2.0 target (ADR 0041 adds a second one) must fail closed when tampered or missing.
        for index, item in enumerate(lock["v2_targets"]):
            name, raw = item["manifest"], originals[item["manifest"]]
            suffix = "" if index == 0 else f"-{item['id']}"
            for label, change in (
                ("v2-manifest-tampered" + suffix, lambda: (contracts / name).write_bytes(raw + b" ")),
                ("v2-manifest-missing" + suffix, lambda: (contracts / name).unlink()),
            ):
                change()
                status = v2_contract_issue(contracts, lock, sha, read_json)
                if status != "V2_CONTRACT_INVALID":
                    raise ValueError(f"2.0 contract control {label} yielded {status!r}")
                rejected[label] = status
            (contracts / name).write_bytes(raw)
        for label, entries in (("v2-not-approved", [{**entry, "status": "PROPOSED"}]), ("v2-absent", [])):
            status = v2_contract_issue(contracts, {**lock, "v2_targets": entries}, sha, read_json)
            if status != "APPROVED_V2_CONTRACT_REQUIRED":
                raise ValueError(f"2.0 contract control {label} yielded {status!r}")
            rejected[label] = status
    result = {"run_id": run_id, "exit": 0, "release_exit": actual.returncode, "release_status": report["status"],
              "blockers": report["blockers"], "rejected": rejected,
              "files_sha256": {path.name: sha(path.read_bytes()) for path in folder.iterdir()}}
    (folder / "receipt.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(run_id)


if __name__ == "__main__":
    main()
