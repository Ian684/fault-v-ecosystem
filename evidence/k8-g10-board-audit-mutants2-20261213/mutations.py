"""Exercise the new G10 checks with targeted changes and disposable artifacts."""
from copy import deepcopy
from hashlib import sha256
import io
import json
from pathlib import Path
from shutil import copytree
import sys
import tarfile
from tempfile import TemporaryDirectory
from unittest.mock import patch
from zlib import crc32

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "tests"))
import audit_g10_board as audit
from run_release_profile import board_audit_result


def rejected(name, message, check, error=ValueError):
    try:
        check()
    except error as exc:
        if message not in str(exc):
            raise AssertionError(f"{name}: rejected for the wrong reason") from exc
        print(f"{name}: {exc}")
    else:
        raise AssertionError(f"{name}: survived")


def write_json(path, value):
    raw = json.dumps(value).encode()
    path.write_bytes(raw)
    return sha256(raw).hexdigest()


def main(hardware, data):
    def pinned(path):
        return audit.hardware_blob(hardware, audit.PIN, path)

    model = json.loads(pinned(audit.MODEL))
    bundles = data / "derived/board/bundles_g10"
    normal = bundles / "B10_K4_50_primary"
    segments = json.loads((normal / "job.json").read_bytes())["segments"]
    audio = (normal / "stream.bin").read_bytes()
    stream = np.frombuffer(audio, dtype=np.int8)
    audit.verify_held_out_source(data, model, stream)
    oracle_job = {"hop": audit.HOP, "segments": [[s * 4 // audit.HOP, nh] for _, s, _, nh in segments]}
    computed = audit.independently_compute(model, stream.astype(np.int64), oracle_job)
    reference = {unit: computed[start * 4 // audit.HOP] for unit, start, _, _ in segments}
    streams = {"B10": audio, "B7": audio, "B6": audit.dense_input(audio, segments)}

    with TemporaryDirectory(dir=HERE) as tmp:
        scratch = Path(tmp)
        for cfg in audit.CONFIGS:
            bundle = scratch / cfg
            copytree(bundles / f"{cfg}_K4_50_primary", bundle)
            manifest = json.loads(pinned(f"{audit.RUN}{cfg}/manifest.json"))
            rows = [json.loads(line) for line in pinned(f"{audit.RUN}{cfg}/receipts.jsonl").splitlines()]
            first_end = 2 + segments[0][3]

            def check(records=rows, identity=manifest):
                return audit.audit_config(cfg, map(json.dumps, records), identity, bundle, reference, streams[cfg])

            assert check()[1] == 13312
            print(f"{cfg} unmodified control: 13312 exact hops")

            def record_case(name, message, mutate):
                altered = deepcopy(rows)
                mutate(altered)
                rejected(name, message, lambda: check(altered))

            def counter_case(frame, counters):
                def mutate(records):
                    records[frame]["words"][14:16] = counters
                    crc = crc32(b"".join(word.to_bytes(4, "little")
                                         for row in records[2:first_end] for word in row["words"]))
                    records[first_end].update(hw_crc=f"{crc:08x}", host_crc=f"{crc:08x}")
                return mutate

            def bundle_case(name, message, filename, mutate):
                target = bundle / filename
                original = target.read_bytes()
                changed = mutate(original)
                altered = rows.copy()
                altered[0] = deepcopy(rows[0])
                begin = altered[0]
                identity = deepcopy(manifest)
                begin["sha256"][filename] = identity["sha256"][filename] = sha256(changed).hexdigest()
                if filename == "job.json":
                    begin.update(job=json.loads(changed), job_sha256=identity["sha256"][filename])
                target.write_bytes(changed)
                try:
                    rejected(name, message, lambda: check(altered, identity))
                finally:
                    target.write_bytes(original)

            if cfg == "B10":
                record_case("zero PARAMS", "board PARAMS", lambda r: r[0]["regs"].update(params=0))
                for status in ("00000001", "00000108", "00000300", "00010100"):
                    record_case(f"final STAT {status}", "final status", lambda r: r[first_end].update(status=status))
                record_case("non-integer frame timestamp", "frame shape", lambda r: r[2]["ts"].__setitem__(1, 1.5))
                record_case("oversized frame span", "timestamp span", lambda r: r[first_end].update(hw_cycles=1))
                record_case("first counters maxed with valid CRC", "counter progression",
                            counter_case(2, [audit.MASK, audit.MASK]))
                record_case("counters regress with valid CRC", "counter progression", counter_case(3, [1, 1]))
                record_case("too many jobs for busy delta with valid CRC", "counter progression",
                            counter_case(3, [rows[2]["words"][14] + 1, rows[2]["words"][15] + 2]))
                record_case("final busy below last frame", "final sequencer busy cycles",
                            lambda r: r[first_end].update(hw_seq_busy=r[first_end - 1]["words"][14] - 1))
            if cfg in ("B10", "B7"):
                def offset_gap(raw):
                    job = json.loads(raw)
                    job["segments"][1][1] += audit.HOP // 4
                    return json.dumps(job).encode()

                bundle_case(f"{cfg} segment gap with matched hashes", "stream segment layout", "job.json", offset_gap)
            if cfg == "B6":
                def duplicate(raw):
                    job = json.loads(raw)
                    job["segments"][3][0] = job["segments"][2][0]
                    return json.dumps(job).encode()

                bundle_case("B6 duplicate unit with matched hashes", "frozen roster", "job.json", duplicate)
                bundle_case("B6 stream byte flip with matched hashes", "reconstructed held-out input", "stream.bin",
                            lambda raw: bytes([raw[0] ^ 1]) + raw[1:])

                def terminal_shift(records, delta):
                    records[first_end]["terminal"]["ts"] += delta

                record_case("B6 terminal timestamp + 2**32", "terminal stamp", lambda r: terminal_shift(r, 1 << 32))
                record_case("B6 terminal gap beyond cycle witness", "timestamp span",
                            lambda r: terminal_shift(r, 1 << 30))
                record_case("B6 final busy exceeds cycles", "final sequencer busy cycles",
                            lambda r: r[first_end].update(hw_seq_busy=r[first_end]["hw_cycles"] + 1))

        sim_folder = audit.ROOT / "evidence" / audit.SIM_AUDIT
        assert len(audit.sim_l2(sim_folder)) == 60
        sim = scratch / "sim"
        sim.mkdir()
        receipt = sim / "receipt.json"
        receipt.write_bytes((sim_folder / receipt.name).read_bytes() + b" ")
        rejected("SIM receipt modification", "SIM receipt hash mismatch", lambda: audit.sim_l2(sim))
        name = f"runs/B10_{audit.KEY}_{audit.HOP}_{audit.ROSTER[0]}.json"
        archive = sim / "records.tar.gz"
        with tarfile.open(sim_folder / archive.name) as tar:
            member = json.load(tar.extractfile(name))
        for field in ("config", "model", "hop", "unit", "status", "exact"):
            raw = json.dumps({**member, field: "wrong"}).encode()
            with tarfile.open(archive, "w:gz") as tar:
                info = tarfile.TarInfo(name)
                info.size = len(raw)
                tar.addfile(info, io.BytesIO(raw))
            pin = write_json(receipt, {"files_sha256": {archive.name: audit.digest(archive)}})
            with patch.object(audit, "SIM_RECEIPT_SHA", pin):
                rejected(f"SIM {field} with valid digests", "member identity", lambda: audit.sim_l2(sim))

        claimed = json.loads(pinned(audit.RUN + "pair_B7_B10.json"))
        own = {field: claimed[field] for field in ("median", "ci95", "n_units", "n_ok")}
        assert audit.hardware_pair_matches(claimed, own)
        for field in ("base", "cand", "model", "hop", "metric"):
            assert not audit.hardware_pair_matches({**claimed, field: "wrong"}, own)
            print(f"hardware pair {field}: mismatch detected")

        old = audit.ROOT / "evidence/k8-g10-board-audit-20261212T145559Z-e9875c7f"
        expected, old_hashes = board_audit_result(old)
        new = scratch / "release"
        new.mkdir()
        sidecar = new / "audit.json"
        new_receipt = new / "receipt.json"
        changed_source = {"tests/audit_g10_board.py": "1" * 64}
        altered = {**json.loads((old / sidecar.name).read_bytes()), "run_id": new.name,
                   "software_sha256": changed_source}
        checksum = write_json(sidecar, altered)
        write_json(new_receipt, {**altered, "files_sha256": {sidecar.name: checksum}})
        assert board_audit_result(new) == (expected, changed_source) and old_hashes != changed_source
        print("release source change: identical results with distinct provenance")
        sidecar.unlink()
        rejected("release missing sidecar", "audit.json", lambda: board_audit_result(new), FileNotFoundError)
        changed = {**altered, "hardware_pair_matches": False}
        checksum = write_json(sidecar, changed)
        rejected("release corrupted sidecar", "digest mismatch", lambda: board_audit_result(new))
        write_json(new_receipt, {**altered, "files_sha256": {sidecar.name: checksum}})
        rejected("release rehashed conflicting sidecar", "disagrees with receipt", lambda: board_audit_result(new))
    print("All targeted mutants rejected.")


if __name__ == "__main__":
    main(*(Path(arg) for arg in sys.argv[1:]))
