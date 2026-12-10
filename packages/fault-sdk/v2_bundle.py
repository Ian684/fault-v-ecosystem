"""Board bundles for the 2.0 target: prepare one from a built image, ingest the board's JSONL against it.

prepare(): the image's load list plus an input stream become manifest.json, load.hex and stream.bin, the format
the device runner (v2_board_run.py) accepts. ingest(): a returned JSONL is accepted only if its `begin` record names
exactly this bundle, the PL identity is the locked one, boots 0 and 1 both completed without error, OUT_COUNT and
OUT_CRC equal the words read, every input was consumed, and each boot's words equal the expected words (a FaultSim
run of the same image, which does not depend on the board).
"""
from hashlib import sha256
import json
from pathlib import Path
import zlib

TARGET = "fv2-pynq-k4_75"
IDENTITY = [0xF2B00100, 4, 0x90083128]


def prepare(image_dir, inputs, mode, results, output_dir):
    image = json.loads((image_dir / "image.json").read_bytes())
    if image.get("target") != TARGET or mode not in ("halt", "stream") or not 0 <= results <= 16384:
        raise ValueError("image or bundle parameters are not for the locked 2.0 target")
    output_dir.mkdir(parents=True)
    load = (image_dir / "load.hex").read_bytes().replace(b"\r\n", b"\n")
    (output_dir / "load.hex").write_bytes(load)
    (output_dir / "stream.bin").write_bytes(b"".join(word.to_bytes(4, "little") for word in inputs))
    files = {name: sha256((output_dir / name).read_bytes()).hexdigest() for name in ("load.hex", "stream.bin")}
    manifest = {"target": TARGET, "mode": mode, "results": results, "files_sha256": files}
    (output_dir / "manifest.json").write_text(json.dumps(manifest, indent=1), encoding="ascii")
    return {**manifest, "loads": load.count(b"\n"), "inputs": len(inputs),
            "manifest_sha256": sha256((output_dir / "manifest.json").read_bytes()).hexdigest()}


def ingest(bundle_dir, jsonl, expected):
    manifest = json.loads((bundle_dir / "manifest.json").read_bytes())
    files = {name: sha256((bundle_dir / name).read_bytes()).hexdigest() for name in manifest["files_sha256"]}
    inputs = len((bundle_dir / "stream.bin").read_bytes()) // 4 if "stream.bin" in files else 0
    events = [json.loads(line) for line in jsonl.read_text(encoding="utf-8").splitlines() if line.strip()]
    begin = events[0] if events else {}
    identity = next((e for e in events if e.get("event") == "identity"), {})
    boots = [e for e in events if e.get("event") == "boot"]
    end = events[-1] if events else {}
    checks = {
        "bundle_manifest_intact": files == manifest["files_sha256"],
        "receipt_names_this_bundle": (begin.get("event") == "begin" and begin.get("files_sha256") == files
                                      and begin.get("target") == TARGET and begin.get("mode") == manifest["mode"]
                                      and begin.get("results") == manifest["results"] and begin.get("inputs") == inputs),
        "locked_pl_identity": [identity.get("id"), identity.get("candidate"), identity.get("params")] == IDENTITY,
        "runner_completed": end.get("event") == "end" and end.get("ok") is True,
        "boots_0_and_1": [b.get("boot") for b in boots] == [0, 1],
    }
    per_boot = []
    for boot in boots:
        words = [word for _, word in boot["entries"]]
        raw = b"".join(word.to_bytes(4, "little") for word in words)
        per_boot.append({"boot": boot["boot"], "words": len(words), "status": f"{boot['status']:08x}",
                         "matches_expected": words == expected,
                         "counters_agree": boot["count"] == len(words) and boot["crc"] == zlib.crc32(raw),
                         "inputs_consumed": boot["pushed"] == boot["consumed"] == inputs,
                         "no_error": not boot["status"] & 0xE0})
    checks["outputs_match_expected"] = bool(per_boot) and all(
        b["matches_expected"] and b["counters_agree"] and b["inputs_consumed"] and b["no_error"] for b in per_boot)
    return {"target": TARGET, "evidence_level": "BOARD_RECORD_REVIEW", "bundle": manifest,
            "jsonl_sha256": sha256(jsonl.read_bytes()).hexdigest(), "checks": checks, "boots": per_boot,
            "verdict": "PASS" if all(checks.values()) else "FAIL"}
