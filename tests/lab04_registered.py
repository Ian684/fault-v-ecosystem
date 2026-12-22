"""LAB04: the approved registration and the statistics of its paired comparison (docs/adr/0052-lab04-registration.md).

contracts/lab04_registration.json fixes everything beforehand. registration() returns it only when the owner approved exactly
that file and none of the locked files changed since.

Statistics, as ADR 0038 and the G10/G10b audits fix them:

- per-unit statistic: median of the unit's warm values after dropping the registered warm-up, over the same hop indices
  on both sides (the external cores hold fewer hops in 16 KiB, and their cost per hop drifts with the index);
- per-unit ratio baseline / candidate (a ratio above 1 means the candidate is faster);
- cell statistic: median of the unit ratios; 95% CI from a paired bootstrap that resamples whole units, in the
  registered unit order, with a fresh numpy default_rng(seed) per cell, interpolated 2.5/97.5 percentiles;
- decision (ADR 0038): a non-limited comparison needs at least 30 independent paired units, complete coverage and
  exact outputs, with errors and timeouts kept in the denominator; a claimed improvement also needs a median
  difference of at least 5% and a CI that excludes 1.
"""
import hashlib
import json
from pathlib import Path
import statistics
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "packages/fault-lab"))
from paired_stats import bootstrap, unit_median  # noqa: E402


def registration(approved=True, root=ROOT):
    """(contract, its sha256, id of the owner's approval). Refuses an unapproved contract unless approved is False."""
    raw = (root / "contracts/lab04_registration.json").read_bytes()
    reg, digest = json.loads(raw), hashlib.sha256(raw).hexdigest()
    for path, pin in reg["locked_files"].items():
        if hashlib.sha256((root / path).read_bytes()).hexdigest() != pin:
            raise ValueError(f"{path} changed after the registration")
    receipts = [json.loads(p.read_bytes()) for p in (root / "evidence").glob("owner-approval-*-lab04-registration/receipt.json")]
    found = [r["run_id"] for r in receipts if r["exit"] == 0 and r["approves_registration_sha256"] == digest]
    if approved and len(found) != 1:
        raise ValueError("the owner has not approved this registration")
    return reg, digest, found[0] if found else None


def compare(base, cand, unit_order, hops, warmup=3, draws=2000, seed=20261203, min_units=30, min_effect=0.05):
    """base, cand: {unit: {"status": str, "exact": bool, "values": [...]}}. Returns the cell result and verdict.

    Units are taken from the registered order only. A unit that is missing, not OK or not exact on either side stays
    in the denominator and makes the cell incomplete. So does a unit with fewer than the registered hops; hops beyond
    them are left out on both sides.
    """
    order = [u for u in unit_order]
    if len(set(order)) != len(order):
        raise ValueError("duplicate units in the registered order")
    extra = (set(base) | set(cand)) - set(order)
    if extra:
        raise ValueError(f"records for unregistered units: {sorted(extra)[:5]}")
    ratios, failed = [], []
    for u in order:
        b, c = base.get(u), cand.get(u)
        if not all(r and r["status"] == "OK" and r["exact"] and len(r["values"]) >= hops for r in (b, c)):
            failed.append(u)
            continue
        ratios.append(unit_median(b["values"][:hops], warmup) / unit_median(c["values"][:hops], warmup))
    result = {"n_units": len(order), "n_ok": len(ratios), "failed_or_missing": failed}
    if ratios:
        result["median"] = statistics.median(ratios)
        result["ci95"] = bootstrap(ratios, draws, seed)
    result["verdict"] = verdict(result, min_units, min_effect)
    return result


def verdict(result, min_units=30, min_effect=0.05):
    if result["n_units"] < min_units:
        return "LIMITED"
    if result["failed_or_missing"] or "median" not in result:
        return "INCOMPLETE"
    lo, hi = result["ci95"]
    median = result["median"]
    if median >= 1 + min_effect and lo > 1:
        return "CANDIDATE_FASTER"
    if median <= 1 / (1 + min_effect) and hi < 1:
        return "BASELINE_FASTER"
    return "NO_CLAIM"
