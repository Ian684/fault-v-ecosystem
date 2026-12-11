"""Check the local acceptance ledger and refuse unsupported release claims."""
from collections import Counter
import csv
from pathlib import Path
import re


def locked_requirements(raw):
    body = raw.decode("utf-8").split("### 16.1", 1)[1].split("### 16.3", 1)[0]
    expected = {}
    for line in body.splitlines():
        cells = [part.strip() for part in line.strip().strip("|").split("|")]
        ident = cells[0]
        if not re.fullmatch(r"(?:[A-Z]{2,3}|O)\d\d", ident):
            continue
        optional = re.fullmatch(r"O\d\d", ident)
        expected[ident] = ("O" if optional else "E", "OPTIONAL" if optional else cells[1],
                           cells[-2], cells[-1])
    return expected


def ledger_rows(ledger, expected):
    with ledger.open(encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream))
    actual = {row["id"]: (row["tier"], row["gate"], row["module"], row["pass_condition"]) for row in rows}
    if len(rows) != len(actual) or actual != expected:
        raise ValueError("acceptance matrix differs from the locked specification")
    if any(row["requirement"] != row["pass_condition"] for row in rows):
        raise ValueError("requirement text differs from the locked matrix")
    return rows


def verified_receipt(base, run_id, digest, sha, read_json):
    if not re.fullmatch(r"[A-Za-z0-9-]+", run_id):
        raise ValueError(f"invalid evidence ID: {run_id}")
    folder = (base / run_id).resolve(strict=True)
    if folder.parent != base.resolve():
        raise ValueError(f"evidence path escapes the registry: {run_id}")
    receipt_path = (folder / "receipt.json").resolve(strict=True)
    if receipt_path.parent != folder:
        raise ValueError(f"receipt path escapes its run: {run_id}")
    raw = receipt_path.read_bytes()
    if sha(raw) != digest:
        raise ValueError(f"receipt hash mismatch: {run_id}")
    receipt = read_json(raw)
    if receipt["run_id"] != run_id:
        raise ValueError(f"incorrect run ID: {run_id}")
    for key in ("files_sha256", "logs_sha256"):
        for name, expected in receipt.get(key, {}).items():
            artifact = (folder / name).resolve(strict=True)
            if not artifact.is_relative_to(folder) or sha(artifact.read_bytes()) != expected:
                raise ValueError(f"artifact mismatch: {run_id}/{name}")
    return receipt


def audit(rows, evidence, sha, read_json):
    checked = {}
    missing = {}
    states = {tier: Counter() for tier in ("E", "O")}
    for row in rows:
        state = row["status"]
        allowed = {"PASS", "PARTIAL", "NOT_RUN", "BLOCKED", "STALE", "FAIL"}
        if row["tier"] == "O":
            allowed.add("REJECTED_OPTIONAL")
        if state not in allowed:
            raise ValueError(f"invalid status for {row['id']}")
        states[row["tier"]][state] += 1
        if state not in {"PASS", "PARTIAL"}:
            continue
        ids = row["evidence_ids"].split()
        hashes = row["artifact_hashes"].split()
        if (not ids or len(ids) != len(hashes) or len(set(ids)) != len(ids)
                or not row["command"].strip() or not row["reviewer"].strip()):
            raise ValueError(f"insufficient evidence for {row['id']}")
        for ident, digest in zip(ids, hashes, strict=True):
            key = (ident, digest)
            if key not in checked and key not in missing:
                try:
                    checked[key] = verified_receipt(evidence, *key, sha, read_json)
                except FileNotFoundError as exc:
                    # A missing raw file is reported as a blocker, not a crash;
                    # a present file with the wrong bytes still raises.
                    missing[key] = Path(exc.filename or "").name or str(exc)
    result = {"rows": len(rows), "evidence_receipts_verified": len(checked), "status_counts": states}
    if missing:
        result["missing_raw_evidence"] = {ident: name for (ident, _), name in sorted(missing.items())}
    return result, checked


def pass_receipt_issue(receipt, target_contracts):
    if receipt.get("status") in {"FAIL", "FAILED", "STALE", "BLOCKED", "NOT_RUN", "PARTIAL"}:
        return "UNSUCCESSFUL_RECEIPT"
    if "exit" in receipt and (type(receipt["exit"]) is not int or receipt["exit"] != 0):
        return "FAILED_RECEIPT"
    if "pass" in receipt and receipt["pass"] is not True:
        return "FAILED_RECEIPT"
    if (receipt.get("evidence_level") == "BOARD_MEASURED" and str(receipt.get("target", "")).startswith("fv2-")
            and "cases" not in receipt and ("control" in receipt or "controls" in receipt)):
        # 2.0 board negative controls (INT07/SDK07): the point is a refusal, often before the PL is touched, so no
        # identity is required. They still need the reviewed runner's hash read on the board, raw runner JSONL, and a
        # PASS verdict for every control and for the normal run that follows it.
        board, files = receipt.get("board"), receipt.get("files_sha256", {})
        controls = receipt.get("controls") if "controls" in receipt else {"control": receipt}
        if (not isinstance(board, dict) or not isinstance(board.get("runner_sha256"), str)
                or len(board["runner_sha256"]) != 64 or receipt.get("mock") is True
                or not isinstance(files, dict) or not any(name.endswith(".jsonl") for name in files)
                or not isinstance(controls, dict) or not controls
                or any(not isinstance(item, dict) or item.get("verdict") != "PASS"
                       or ("after" in item and (not isinstance(item["after"], dict)
                                                or item["after"].get("verdict") != "PASS"))
                       for item in controls.values())):
            return "INVALID_PHYSICAL_PROVENANCE"
    elif receipt.get("evidence_level") == "BOARD_MEASURED" and str(receipt.get("target", "")).startswith("fv2-"):
        # 2.0 board receipts hold one raw JSONL per case, each with the PL identity the device read back.
        board, cases, files = receipt.get("board"), receipt.get("cases"), receipt.get("files_sha256", {})
        if (not isinstance(board, dict) or not isinstance(board.get("runner_sha256"), str)
                or len(board["runner_sha256"]) != 64 or not isinstance(cases, dict) or not cases
                or receipt.get("mock") is True
                or any(f"{name}.jsonl" not in files or not isinstance(case, dict)
                       or not isinstance(case.get("identity"), list) or not case["identity"]
                       or type(case["identity"][0]) is not int or case["identity"][0] <= 0
                       for name, case in cases.items())):
            return "INVALID_PHYSICAL_PROVENANCE"
    elif receipt.get("evidence_level") == "BOARD_MEASURED":
        board = receipt.get("board")
        if (not isinstance(board, dict) or type(board.get("id")) is not int or board["id"] <= 0
                or "physical.jsonl" not in receipt.get("files_sha256", {})
                or receipt.get("execution_scope") in {"RTL_ONLY", "LOCAL_PREPARE", "SIM"}
                or receipt.get("mock") is True):
            return "INVALID_PHYSICAL_PROVENANCE"
    target = receipt.get("target")
    if target is not None and (not isinstance(target, str) or target not in target_contracts):
        return "UNKNOWN_TARGET_RECEIPT"
    if target in target_contracts:
        locked = target_contracts[target]
        for field in ("hardware_commit", "contract_sha256"):
            if field in receipt and receipt[field] != locked[field]:
                return "STALE_TARGET_RECEIPT"
    if not any(receipt.get(key) for key in ("files_sha256", "logs_sha256")):
        return "MISSING_RAW_EVIDENCE"
    return None


# The local registry only contains derived v1 profiles. The approved 2.0
# linkage, physical witness and H2 identities are separate release inputs.
EXTERNAL_BLOCKERS = {"target": "APPROVED_V2_CONTRACT_REQUIRED", "board": "PHYSICAL_ATTESTATION_REQUIRED",
                     "h2": "CORE_H2_IDENTITY_REQUIRED"}


def v2_contract_issue(contracts, lock, sha, read_json):
    """None when the lock names an owner-approved 2.0 target whose manifest bytes still match."""
    entries = lock.get("v2_targets") or []
    if not entries:
        return "APPROVED_V2_CONTRACT_REQUIRED"
    for entry in entries:
        if entry.get("status") not in {"APPROVED_STAGED", "ACTIVE"}:
            return "APPROVED_V2_CONTRACT_REQUIRED"
        name = entry["manifest"]
        if "/" in name or "\\" in name or name.startswith("."):
            return "V2_CONTRACT_INVALID"
        try:
            raw = (contracts / name).read_bytes()
        except FileNotFoundError:
            return "V2_CONTRACT_INVALID"
        if sha(raw) != entry["contract_sha256"]:
            return "V2_CONTRACT_INVALID"
        manifest = read_json(raw)
        if (manifest.get("id") != entry["id"] or manifest.get("status") != "APPROVED"
                or manifest.get("owner_approval", {}).get("approved") is not True
                or manifest.get("hardware_commit") != entry["hardware_commit"]):
            return "V2_CONTRACT_INVALID"
    return None


def preflight(root, specification, target, sha, read_json, external=None):
    limits = read_json((root / "contracts/specs.lock.json").read_bytes())
    raw = specification.read_bytes()
    if sha(raw) != limits["Fault-V_Ecosystem_Codex_Development_Spec.md"]:
        raise ValueError("specification hash mismatch")
    rows = ledger_rows(root / "docs/acceptance/ACCEPTANCE.csv", locked_requirements(raw))
    result, receipts = audit(rows, root / "evidence", sha, read_json)
    lock = read_json((root / "contracts/target.lock.json").read_bytes())
    target_contracts = {profile["id"]: {"hardware_commit": lock["hardware_commit"],
                                       "contract_sha256": profile["contract_sha256"]}
                        for profile in lock["targets"]}
    if target not in target_contracts:
        raise ValueError(f"unknown release target: {target}")
    issue = v2_contract_issue(root / "contracts", lock, sha, read_json)
    if issue is None:
        # Receipts may name a locked, approved 2.0 target; it is not a release target until ACTIVE.
        target_contracts.update({entry["id"]: {"hardware_commit": entry["hardware_commit"],
                                               "contract_sha256": entry["contract_sha256"]}
                                 for entry in lock["v2_targets"]})
    if external is None:
        external = dict(EXTERNAL_BLOCKERS)
        if issue:
            external["target"] = issue
        else:
            del external["target"]
    status, blockers = decide(rows, receipts, target_contracts, external)
    return {"status": status, "target": target, **result, "blockers": blockers}


def decide(rows, receipts, target_contracts, external):
    blockers = {}
    for row in rows:
        if row["tier"] != "E":
            continue
        ident = row["id"]
        if row["status"] != "PASS":
            blockers[ident] = row["status"]
            continue
        keys = list(zip(row["evidence_ids"].split(), row["artifact_hashes"].split(), strict=True))
        if any(key not in receipts for key in keys):
            blockers[ident] = "MISSING_RAW_EVIDENCE"
            continue
        items = [receipts[key] for key in keys]
        issues = [pass_receipt_issue(entry, target_contracts) for entry in items]
        invalid = next((issue for issue in issues if issue not in {None, "MISSING_RAW_EVIDENCE"}), None)
        if invalid:
            blockers[ident] = invalid
        elif None not in issues:
            blockers[ident] = "MISSING_RAW_EVIDENCE"
    blockers.update(external)
    status = "RELEASE_BLOCKED" if blockers else "RELEASE_CANDIDATE"
    return status, blockers
