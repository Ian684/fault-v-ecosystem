"""Verify claim references and evidence levels below the local evidence root."""
import csv
import re

from release_check import verified_receipt

LEVELS = {"SIM", "SYNTH", "ROUTED", "FORMAL_BOUNDED", "FORMAL_PROVEN", "HISTORICAL_REPORT",
          "ASIC_ESTIMATED", "BOARD_MEASURED", "BOARD_RECORD_REVIEW", "SILICON_MEASURED"}
FIELDS = ["claim_id", "evidence_level", "scope", "statement", "run_id", "receipt_sha256", "limitation"]


def read_receipt(root, run, digest, sha, read_json):
    if not re.fullmatch(r"[0-9a-f]{64}", digest):
        raise ValueError("receipt_sha256 must be a lowercase SHA-256 digest")
    return verified_receipt(root / "evidence", run, digest, sha, read_json)


def receipt_level(receipt):
    if "evidence_level" in receipt:
        return receipt["evidence_level"]
    # A sweep may include candidates from several sources. Only a single explicit
    # level shared by all candidates can be cited as one claim source.
    levels = {row["evidence_level"] for row in receipt.get("candidates", [])}
    return next(iter(levels)) if len(levels) == 1 else None


def v2_linkage(root, receipt, read_json):
    """A claim on a 2.0 receipt must name a locked v2 target, its contract and hardware commit."""
    target = receipt.get("target")
    if not isinstance(target, str) or not target.startswith("fv2-"):
        return None
    registry = read_json((root / "contracts" / "target.lock.json").read_bytes())
    entry = next((item for item in registry.get("v2_targets", []) if item["id"] == target), None)
    if (entry is None or receipt.get("contract_sha256") != entry["contract_sha256"]
            or receipt.get("hardware_commit") != entry["hardware_commit"]):
        raise ValueError(f"2.0 receipt is not linked to the locked target: {target}")
    return entry["status"]


def verify_claims(root, index, sha, read_json):
    with index.open(encoding="utf-8", newline="") as stream:
        reader = csv.DictReader(stream)
        if reader.fieldnames != FIELDS:
            raise ValueError("unexpected claim index fields")
        rows = list(reader)
    if not rows:
        raise ValueError("claim index is empty")
    claims = {}
    for row in rows:
        ident = row["claim_id"]
        if (not ident or re.fullmatch(r"[A-Z][A-Z0-9-]+", ident) is None or ident in claims
                or row["evidence_level"] not in LEVELS or not all(row[k] and row[k].strip() for k in
                                                                 ("scope", "statement", "limitation"))):
            raise ValueError(f"invalid or repeated claim: {ident}")
        receipt = read_receipt(root, row["run_id"], row["receipt_sha256"], sha, read_json)
        # LAB09 / REL02 delta D18: a claim may only cite a run that conforms to the run schema.
        from run_schema import classify
        if not classify(root / "evidence" / row["run_id"]).get("claim_citable"):
            raise ValueError(f"claim cites a run that does not conform to the run schema: {ident}")
        if (type(receipt.get("exit")) is not int or receipt["exit"] != 0
                or receipt_level(receipt) != row["evidence_level"]):
            raise ValueError(f"failed or incompatible evidence: {ident}")
        for candidate in receipt.get("candidates", []):
            ref = candidate["receipt"]
            child = read_receipt(root, ref["id"], ref["sha256"], sha, read_json)
            if (child.get("exit") != 0 or child.get("variant") != candidate["id"]
                    or receipt_level(child) != row["evidence_level"]):
                raise ValueError(f"invalid child receipt: {ident}")
        try:
            linked = v2_linkage(root, receipt, read_json)
        except ValueError as error:
            raise ValueError(f"{error}: {ident}") from error
        parent = (root / "evidence" / row["run_id"]).resolve()
        if row["evidence_level"] == "BOARD_RECORD_REVIEW":
            raw = read_json((parent / "audit.json").read_bytes())
            if (receipt != {**raw, "files_sha256": receipt["files_sha256"]}
                    or receipt["normal"]["distinct_windows"] + receipt["replays"] != receipt["sustained"]["windows"]):
                raise ValueError(f"archived board counts or audit identity differ: {ident}")
        claims[ident] = {key: row[key] for key in FIELDS if key != "claim_id"}
        if linked:
            claims[ident]["v2_target_status"] = linked
    return {"status": "VERIFIED", "scope": "Local receipt and declared evidence-level integrity", "claims": claims}
