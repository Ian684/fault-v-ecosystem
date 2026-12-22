"""LAB04 audit frame for the prospective external-core registration that ADR 0038 says is needed.

The registration itself is not written yet (hardware drafts it, the owner approves it; our proposal is in
docs/coordination/LAB04_REGISTRATION_INPUT.md). This module holds the parts
that ADR 0038 and the G10/G10b audits already fix, so the audit can run the day the registration and its raw records
exist:

- per-unit statistic: median of the unit's warm values after dropping the registered warm-up, over the same hop indices
  on both sides (the external cores hold fewer hops in 16 KiB, and their cost per hop drifts with the index);
- per-unit ratio baseline / candidate (a ratio above 1 means the candidate is faster);
- cell statistic: median of the unit ratios; 95% CI from a paired bootstrap that resamples whole units, in the
  registered unit order, with a fresh numpy default_rng(seed) per cell, interpolated 2.5/97.5 percentiles;
- decision (ADR 0038): a non-limited comparison needs at least 30 independent paired units, complete coverage and
  exact outputs, with errors and timeouts kept in the denominator; a claimed improvement also needs a median
  difference of at least 5% and a CI that excludes 1.

Everything run-specific comes from REGISTRATION, which refuses to load while any field is still TO_FILL.
"""
from pathlib import Path
import statistics
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "packages/fault-lab"))
from paired_stats import bootstrap, unit_median  # noqa: E402

TO_FILL = "TO_FILL"
REGISTRATION = {
    "hardware_commit": TO_FILL,     # the freeze commit that holds the approved registration
    "registration_path": TO_FILL,   # hardware ADR / registry file
    "owner_approval": TO_FILL,      # evidence id of the owner's approval
    "cores": TO_FILL,               # e.g. {"B3": ..., "B4": ..., "B5": ...} with pins and flags
    "candidate": "B10",
    "cells": TO_FILL,               # [(model, hop), ...]
    "hops": TO_FILL,                # {(model, hop): number of hops}, fixed before the run
    "unit_order": TO_FILL,          # registered order of independent units; bootstrap draws depend on it
    "metric": TO_FILL,              # boundary, e.g. stamped L2 cycles as in ADR 0038
    "warmup": 3,
    "draws": 2000,
    "seed": 20261203,
    "min_units": 30,
    "min_effect": 0.05,
    "board": TO_FILL,               # bitstream identity if the registration includes a board pairing
}


def check_registration(reg):
    missing = sorted(k for k, v in reg.items() if v == TO_FILL)
    if missing:
        raise ValueError("registration incomplete: " + ", ".join(missing))
    return reg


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
