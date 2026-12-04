"""Present the verified local FPGA sweep without starting a tool job."""
from hashlib import sha256
import sys

from refresh_demo import ROOT

sys.path.insert(0, str(ROOT))
from fv import read_json

sys.path.insert(0, str(ROOT / "packages/fault-lab"))
from release_check import verified_receipt
from sweep import METRICS, frontier

BATCH = "k5-sweep-20261204T115417Z-b874fc65"
BATCH_SHA = "ea43ac557820e7cdc7a9fe623b213d3976700f4e92c1fdd1b2db7786ad046570"


def verified_sweep():
    evidence = ROOT / "evidence"
    digest = lambda raw: sha256(raw).hexdigest()
    batch = verified_receipt(evidence, BATCH, BATCH_SHA, digest, read_json)
    objective, constraint = (batch["spec"][name] for name in ("objectives", "constraints"))
    pareto = frontier(batch["candidates"], objective, constraint)
    if pareto != batch["pareto"]:
        raise ValueError("recorded synthesis frontier differs from recomputation")
    selected = {name for group in pareto["groups"] for name in group["ids"]}
    rows = []
    for row in batch["candidates"]:
        ref = row["receipt"]
        source = verified_receipt(evidence, ref["id"], ref["sha256"], digest, read_json)
        metrics = {name: {"value": source[name], "unit": unit} for name, unit in METRICS.items()}
        if (batch["exit"] or row["status"] != "PASS" or source["exit"] or row["evidence_level"] != "SYNTH"
                or source["evidence_level"] != "SYNTH" or metrics != row["metrics"] or source["variant"] != row["id"]
                or (source["part"], source["period_ns"]) != ("xc7z020clg400-1", 20)):
            raise ValueError("recorded synthesis result differs from source")
        rows.append({"id": row["id"], "lut_count": source["lut_count"], "setup_slack_ns": source["setup_slack_ns"],
                     "pareto": row["id"] in selected, "receipt": ref["id"]})
    return {"source": BATCH, "evidence": "SYNTH", "part": "xc7z020clg400-1", "period_ns": 20, "rows": rows}
