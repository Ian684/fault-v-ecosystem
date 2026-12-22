"""Check the local acceptance ledger and refuse unsupported release claims."""
from collections import Counter
import csv
from hashlib import sha256
import json
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))  # the board tools load this file by its path
from board_attestation import attestation_issue  # noqa: E402


# Runner revisions reviewed in ADR 0024 and the REL02 delta review.
REVIEWED_RUNNERS = (
    "69d358c6e8e575826633455cab45c333eb4a33f5a6e3a751de96b0a224127a58",
    "3c6af13f3bd924fcba2c8f027b431342c3b1d70aa77d574387186c5e32cc06d6",
    "f4f2d16b969fd740731032d968306434ac8bf49b7063131fd83706ac71d47f64",
    "0bb81f549d14900cf035d468d11e6aa7be08381c4500f82aa0b16fa3d6526e28",
    # ADR 0043: target-aware runner; owner approval in chat 2026-12-19 (evidence/owner-approval-20261219-runner-h2t),
    # no independent code review.
    "548b17b70643ea423533a4afa8bc9bce64eac1467be9089ea570071d6946d52b",
)
LEGACY_CONTROL_DIGESTS = {
    "k8-v2-board-bitstream-negative-20261211T011718Z-41cc905b":
        "8bdbcd2a2d4b5f8716234050828aafd22b86681cabc4f9793a27f98bf34491e5",
    "k8-v2-board-controls-20261211T013253Z-c65a8ccb":
        "174f0f9517a489deac47c290108e7801f3b7c4e69bdfea48033f5ae3303ff587",
}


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
    inside = {}
    for key in ("files_sha256", "logs_sha256"):
        for name, expected in receipt.get(key, {}).items():
            artifact = folder / name
            # Each folder is resolved once: resolving every file from the drive root took longer than reading it.
            if artifact.parent not in inside:
                inside[artifact.parent] = artifact.parent.resolve(strict=True).is_relative_to(folder)
            if (not inside[artifact.parent] or artifact.is_symlink()
                    or sha(artifact.read_bytes()) != expected):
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


def control_logs_valid(controls, files, folder):
    if not isinstance(controls, dict) or not controls or folder is None:
        return False
    folder = folder.resolve()
    paths = set()
    for name, control in controls.items():
        if not isinstance(name, str) or not name.strip() or not isinstance(control, dict):
            return False
        filename = control.get("file", f"{name}.jsonl")
        if not isinstance(filename, str) or not filename.endswith(".jsonl") or filename not in files:
            return False
        try:
            path = (folder / filename).resolve(strict=True)
            if not path.is_relative_to(folder) or path in paths:
                return False
            paths.add(path)
            raw = path.read_bytes()
            if sha256(raw).hexdigest() != files[filename]:
                return False
            events = [json.loads(line) for line in raw.decode("utf-8").splitlines()]
        except (OSError, ValueError, RuntimeError):
            return False
        if any(not isinstance(event, dict) for event in events):
            return False
        if control.get("refused_before_programming") is True:
            if [event.get("event") for event in events] != ["begin", "end"]:
                return False
        elif not any(event.get("event") == "identity" and type(event.get("id")) is int and event["id"] > 0
                     for event in events):
            return False
    return True


def control_receipt_valid(receipt, target_contracts, files, folder, row_receipts):
    if "cases" in receipt:
        return False
    if "controls" in receipt:
        controls = receipt["controls"]
        return control_logs_valid(controls, files, folder) and all(
            item.get("verdict") == "PASS" and isinstance(item.get("after"), dict)
            and item["after"].get("verdict") == "PASS"
            and item["after"].get("runner_exit", 0) == 0 for item in controls.values()
        )
    name, after_id = receipt.get("control"), receipt.get("after_run_id")
    if not isinstance(name, str) or not isinstance(after_id, str) or receipt.get("verdict") != "PASS":
        return False
    after = (row_receipts or {}).get(after_id)
    return (after is not None and after.get("target") == receipt["target"] and after.get("kind") != "control"
            and after.get("evidence_level") == "BOARD_MEASURED"
            and pass_receipt_issue(after, target_contracts) is None
            and after.get("verdict", "PASS") == "PASS"
            and all(case.get("verdict", "PASS") == "PASS" for case in after["cases"].values())
            and control_logs_valid({name: receipt}, files, folder))


def pass_receipt_issue(receipt, target_contracts, *, digest=None, folder=None, row_receipts=None):
    if receipt.get("status") in {"FAIL", "FAILED", "STALE", "BLOCKED", "NOT_RUN", "PARTIAL"}:
        return "UNSUCCESSFUL_RECEIPT"
    if "exit" in receipt and (type(receipt["exit"]) is not int or receipt["exit"] != 0):
        return "FAILED_RECEIPT"
    if "pass" in receipt and receipt["pass"] is not True:
        return "FAILED_RECEIPT"
    target = receipt.get("target")
    v2_board = (receipt.get("evidence_level") == "BOARD_MEASURED"
                and isinstance(target, str) and target.startswith("fv2-"))
    legacy = False
    if v2_board:
        board, cases, files = receipt.get("board"), receipt.get("cases"), receipt.get("files_sha256", {})
        if (not isinstance(board, dict) or board.get("runner_sha256") not in REVIEWED_RUNNERS
                or not isinstance(files, dict) or receipt.get("mock") is True):
            return "INVALID_PHYSICAL_PROVENANCE"
        # decide supplies the digest of the receipt bytes already verified by audit.
        legacy = digest is not None and digest == LEGACY_CONTROL_DIGESTS.get(receipt.get("run_id"))
        if not legacy:
            if receipt.get("kind") == "control":
                if not control_receipt_valid(receipt, target_contracts, files, folder, row_receipts):
                    return "INVALID_PHYSICAL_PROVENANCE"
            elif not isinstance(cases, dict) or not cases or any(
                f"{name}.jsonl" not in files or not isinstance(case, dict)
                or not isinstance(case.get("identity"), list) or not case["identity"]
                or type(case["identity"][0]) is not int or case["identity"][0] <= 0
                for name, case in cases.items()
            ):
                return "INVALID_PHYSICAL_PROVENANCE"
    elif receipt.get("evidence_level") == "BOARD_MEASURED":
        board = receipt.get("board")
        if (not isinstance(board, dict) or type(board.get("id")) is not int or board["id"] <= 0
                or "physical.jsonl" not in receipt.get("files_sha256", {})
                or receipt.get("execution_scope") in {"RTL_ONLY", "LOCAL_PREPARE", "SIM"}
                or receipt.get("mock") is True):
            return "INVALID_PHYSICAL_PROVENANCE"
    if target is not None and (not isinstance(target, str) or target not in target_contracts):
        return "UNKNOWN_TARGET_RECEIPT"
    if target in target_contracts:
        locked = target_contracts[target]
        for field in ("hardware_commit", "contract_sha256"):
            if (field in receipt or (v2_board and not legacy)) and receipt.get(field) != locked[field]:
                return "STALE_TARGET_RECEIPT"
    if not any(receipt.get(key) for key in ("files_sha256", "logs_sha256")):
        return "MISSING_RAW_EVIDENCE"
    return None


# The local registry only contains derived v1 profiles. The approved 2.0
# linkage, physical witness and H2 identities are separate release inputs.
EXTERNAL_BLOCKERS = {"target": "APPROVED_V2_CONTRACT_REQUIRED", "board": "PHYSICAL_ATTESTATION_REQUIRED",
                     "h2": "CORE_H2_IDENTITY_REQUIRED"}


EXTERNAL_WAITING = {
    "target": "owner: 核准 2.0 目標契約，或還原鎖定的契約檔",
    "board": "owner: 格式已核准。最後一次上板之後，看過執行清單再回答五題、寫一句陳述並附上設備紀錄（ADR 0047）",
    "h2": "owner: 決定核心 H2 身分，或還原它綁定的審核收據",
    "matrix": "執行者: 啟動時沒有提供凍結規格，尚未核對驗收矩陣本身；加上 --spec 再執行",
}


def explain(rows, blockers):
    """What each blocker needs and who it waits for. Rows say so themselves: the ledger's limitations text ends with
    "Waiting on: WHO: WHAT". Nothing is guessed for a row that does not say it."""
    by_id = {row["id"]: row for row in rows}
    result = {}
    for ident, code in blockers.items():
        row = by_id.get(ident)
        if row is None:
            result[ident] = {"blocker": code, "waiting_on": EXTERNAL_WAITING.get(ident, "not stated")}
            continue
        stated = re.search(r"Waiting on: ([^:]+: .+)$", row.get("limitations", "").strip())
        waiting = (stated[1] if stated else "not stated in the ledger") if row["status"] != "PASS" else \
            "ecosystem: the row is PASS but its evidence no longer checks out"
        result[ident] = {"blocker": code, "requirement": row["pass_condition"], "waiting_on": waiting}
    return result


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


def h2_identity_issue(root, sha, read_json):
    """None when the owner-decided core H2 identity (contracts/h2_identity.lock.json) is bound to a passing audit
    receipt that recomputed exactly the locked layout and netlist hashes; otherwise a blocker code."""
    lock_path = root / "contracts/h2_identity.lock.json"
    if not lock_path.is_file():
        return "CORE_H2_IDENTITY_REQUIRED"
    lock = read_json(lock_path.read_bytes())
    if not (root / lock.get("decision_record", "")).is_file():
        return "CORE_H2_DECISION_MISSING"
    path = root / "evidence" / lock["audit_run_id"] / "receipt.json"
    if not path.is_file():
        return "CORE_H2_AUDIT_MISSING"
    raw = path.read_bytes()
    if sha(raw) != lock["audit_receipt_sha256"]:
        return "CORE_H2_AUDIT_HASH_MISMATCH"
    receipt = read_json(raw)
    if receipt.get("exit") != 0 or receipt.get("run_id") != lock["audit_run_id"]:
        return "CORE_H2_AUDIT_FAILED"
    if not str(receipt.get("upstream_commit", "")).startswith(lock["hardware_commit"]):
        return "CORE_H2_COMMIT_MISMATCH"
    # Every locked artifact hash must appear, for that artifact, in the audit's recomputed WSL hashes.
    found = {}

    def walk(node):
        if isinstance(node, dict):
            for key, value in node.items():
                if isinstance(value, str) and len(value) == 64:
                    found.setdefault(key, set()).add(value)
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)
    walk(receipt.get("archive", {}))   # the audit's WSL sha256 of the large artifacts
    for name, digest in lock["artifacts_sha256"].items():
        if not any(key.endswith("/" + name) and digest in values for key, values in found.items()):
            return "CORE_H2_ARTIFACT_MISMATCH"
    return None


def preflight(root, specification, target, sha, read_json, external=None, explained=False):
    """Without the frozen specification (Studio's progress panel) the matrix itself cannot be checked, so the result
    then always keeps a `matrix` blocker."""
    ledger = root / "docs/acceptance/ACCEPTANCE.csv"
    if specification is None:
        with ledger.open(encoding="utf-8", newline="") as stream:
            rows = list(csv.DictReader(stream))
    else:
        limits = read_json((root / "contracts/specs.lock.json").read_bytes())
        raw = specification.read_bytes()
        if sha(raw) != limits["Fault-V_Ecosystem_Codex_Development_Spec.md"]:
            raise ValueError("specification hash mismatch")
        rows = ledger_rows(ledger, locked_requirements(raw))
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
        h2 = h2_identity_issue(root, sha, read_json)
        if h2:
            external["h2"] = h2
        else:
            del external["h2"]
        witness = attestation_issue(root, receipts, sha, read_json, verified_receipt)
        if witness:
            external["board"] = witness
        else:
            del external["board"]
    if specification is None:
        external = {**external, "matrix": "SPECIFICATION_NOT_CHECKED"}
    status, blockers = decide(rows, receipts, target_contracts, external, evidence=root / "evidence")
    report = {"status": status, "target": target, **result, "blockers": blockers}
    if explained:
        report["explanation"] = explain(rows, blockers)
    return report


def decide(rows, receipts, target_contracts, external, *, evidence=None):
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
        items = {run_id: receipts[run_id, digest] for run_id, digest in keys}
        issues = [pass_receipt_issue(items[run_id], target_contracts, digest=digest, row_receipts=items,
                                     folder=evidence / run_id if evidence is not None else None)
                  for run_id, digest in keys]
        invalid = next((issue for issue in issues if issue not in {None, "MISSING_RAW_EVIDENCE"}), None)
        if invalid:
            blockers[ident] = invalid
        elif None not in issues:
            blockers[ident] = "MISSING_RAW_EVIDENCE"
    blockers.update(external)
    status = "RELEASE_BLOCKED" if blockers else "RELEASE_CANDIDATE"
    return status, blockers
