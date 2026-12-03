"""Hash the two existing research data deliveries without changing their splits."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
from uuid import uuid4


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def main():
    root = Path(__file__).resolve().parents[2]
    data = root.parent / "Fault_V2_Diamond/data"
    cwru = data / "cwru"
    speech = data / "speech_commands"
    extracted = speech / "extract"
    hashes = {}
    for line in (cwru / "SHA256SUMS").read_text().splitlines():
        match = re.fullmatch(r"([0-9a-f]{64}) [ *]([0-9]+\.mat)", line)
        if not match or match[2] in hashes:
            raise ValueError("ambiguous CWRU inventory")
        hashes[match[2]] = {"expected_sha256":match[1],"actual_sha256":sha(cwru/match[2])}
    if not hashes or set(hashes) != {p.name for p in cwru.glob("*.mat")}:
        raise ValueError("incomplete CWRU inventory")
    lists = {}
    groups = {}
    for split in ("validation", "testing"):
        path=extracted/f"{split}_list.txt"
        entries = path.read_text(encoding="utf-8").splitlines()
        if len(entries) != len(set(entries)) or not entries:
            raise ValueError(f"duplicate or empty {split} membership")
        speakers=set()
        for item in entries:
            match=re.fullmatch(r"[a-z_]+/([0-9a-f]+)_nohash_\d+\.wav",item)
            if not match or not (extracted/item).is_file():
                raise ValueError(f"missing or malformed {split} sample: {item}")
            speakers.add(match[1])
        lists[split]={"list_sha256":sha(path),"samples":len(entries),"speakers":len(speakers)}
        groups[split]=speakers
    overlap = len(groups["testing"] & groups["validation"])
    bad = sum(info["expected_sha256"] != info["actual_sha256"] for info in hashes.values())
    archive = speech/"speech_commands_v0.02.tar.gz"
    run_id=datetime.now(timezone.utc).strftime("v1-data-%Y%m%dT%H%M%SZ-")+uuid4().hex[:8]
    folder=root/"evidence"/run_id
    folder.mkdir()
    result={"run_id":run_id,"exit":int(bool(overlap or bad)),
            "scope":"Content identity intake only; pilot assets are not frozen research splits.",
            "cwru":{"source":"https://engineering.case.edu/bearingdatacenter/welcome",
                    "recording_files":len(hashes),"sha_mismatches":bad,"license_status":"PENDING",
                    "files":hashes},
            "speech_commands":{"source":"https://arxiv.org/abs/1804.03209","version":"v0.02",
                               "archive_bytes":archive.stat().st_size,"archive_sha256":sha(archive),
                               "provided_lists":lists,"validation_testing_speaker_overlap":overlap,
                               "included_license_sha256":sha(extracted/"LICENSE") if (extracted/"LICENSE").is_file() else None},
            "script_sha256":sha(Path(__file__))}
    (folder/"receipt.json").write_text(json.dumps(result,indent=2)+"\n",encoding="utf-8")
    print(json.dumps({"run_id":run_id,"exit":result["exit"],"cwru_files":len(hashes),"cwru_mismatches":bad,
                      "speech":result["speech_commands"]},indent=2))
    return result["exit"]


if __name__=="__main__":
    raise SystemExit(main())
