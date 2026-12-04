"""Recompute the published G2 v1 profile totals from pinned Git artifacts."""
import argparse
from datetime import datetime, timezone
from hashlib import sha256
import json
from math import isclose
from pathlib import Path
import subprocess
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[2]
SOURCE = "a852f05b3dc2eee90069e3f21ec6333753bed345"
PROFILE = "profile_fv2_fw_b1_MODE_STREAM.json"
REGIONS = "profile_regions_b1_stream.json"


def audit(profile, regions):
    states = profile["states"]
    elapsed = profile["elapsed"]
    windows = profile["warm_windows"]
    retired = profile["events"]["retired"]
    if (any(type(value) is not int or value <= 0 for value in (elapsed, windows, retired))
            or any(type(value) is not int or value < 0 for value in states.values())
            or profile["conservation_ok"] is not True or profile["overflow"] is not False
            or sum(states.values()) != elapsed
            or profile["pc_cycles_total"] != elapsed or regions["total_cycles"] != elapsed):
        raise ValueError("state, elapsed and PC cycle totals do not reconcile")

    shares = {state: cycles / elapsed for state, cycles in states.items() if cycles}
    reported = profile["state_share"]
    if shares.keys() != reported.keys() or any(not isclose(value, reported[state])
                                                 for state, value in shares.items()):
        raise ValueError("state proportions disagree with the cycle counts")
    cycles_per_window, cpi = elapsed / windows, elapsed / retired
    if not isclose(cycles_per_window, profile["cycles_per_window"]) or not isclose(cpi, profile["cpi"]):
        raise ValueError("derived cycles/window or CPI disagrees with the profile")
    region_shares = list(regions["region_share"].values())
    if (not region_shares or not all(0 <= share <= 1 for share in region_shares)
            or not isclose(sum(region_shares), 1, rel_tol=0, abs_tol=len(region_shares) * 0.00005 + 1e-12)):
        raise ValueError("rounded regional proportions do not reconcile")
    return {"elapsed_cycles": elapsed, "warm_windows": windows, "retired": retired,
            "cycles_per_window": cycles_per_window, "cpi": cpi, "fetch_share": shares["FETCH"],
            "rounded_region_share_sum": round(sum(region_shares), 4)}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--hardware", type=Path, required=True)
    args = cli.parse_args()
    blobs = {name: subprocess.check_output(["git", "-C", str(args.hardware), "show",
                                            f"{SOURCE}:v2/verify/fw_v1/{name}"])
             for name in (PROFILE, REGIONS)}
    result = audit(json.loads(blobs[PROFILE]), json.loads(blobs[REGIONS]))
    run_id = datetime.now(timezone.utc).strftime("k3-g2-profile-%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    folder = ROOT / "evidence" / run_id
    folder.mkdir()
    for name, raw in blobs.items():
        (folder / name).write_bytes(raw)
    receipt = {"run_id": run_id, "exit": 0, "hardware_commit": SOURCE,
               "scope": "Arithmetic audit of committed v1 SoC RTL instrumentation summaries. No fresh RTL run or v2 handoff.",
               "result": result, "files_sha256": {name: sha256(raw).hexdigest() for name, raw in blobs.items()}}
    (folder / "receipt.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps(receipt, indent=2))


if __name__ == "__main__":
    main()
