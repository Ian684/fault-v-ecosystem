"""Independently recompute the hardware G10 board run (PYNQ-Z2, K4_50) from its raw receipts.

Not used: the hardware verify_g10_receipts.py, analyze.py, verified.json or pair_B7_B10.json (they are compared, not trusted).

Inputs, read only:
- the hardware repository at a pinned commit, through git objects: the run folder (receipts.jsonl, manifest.json,
  SHA256SUMS, pair_B7_B10.json) and the frozen model;
- the board bundles on disk, bound to the committed manifests by sha256;
- the official held-out WAV files, from which the int8 audio stream is rebuilt (same procedure as the G8 audit);
- the SIM records archived by the ecosystem's own G10 audit (records.tar.gz, bound by that receipt's sha256).

Checked per configuration: board identity and MMIO self-check; every hop's markers, hop order and timestamp order;
logits and class against the ecosystem NumPy oracle; per-segment CRC32, word counters, boot and error fields; the B6
terminal stamp. For B10 and B7: L2 = OUT_TS(class word) - OUT_TS(F3 stamp) mod 2^32 per hop, compared with the
frozen SIM L2 hop for hop; the B7/B10 ratio of per-unit warm (hop >= 3) median L2, median over units and the
registered paired bootstrap (ADR-0024 §6, written here from the ADR text). B6 L2 is host-limited by registration and
is not compared or paired.
"""
import argparse
from datetime import datetime, timezone
from hashlib import file_digest, sha256
import io
import json
from pathlib import Path
import statistics
import tarfile
from uuid import uuid4
from zlib import crc32

import numpy as np

from audit_g8_board import independently_compute, require, verify_held_out_source
from run_rtl import ROOT, hardware_blob

PIN = "76ef32fbde99a8f33657fc7f54ef5591af8ae114"
RUN = "v2/evidence/g10/board/20261212T102658Z/"
MODEL = "v2/models/speech_pilot/kws10_c/model_flat_s1.json"
MODEL_SHA = "478419981b90922688fd71c6d0b8df8fea6da97db3d9d63da726d26d9d686416"
BIT_SHA = "d2ac044e3fcd87552c8289a328df2a0929aa2d54bac6524cf28ce53db7e16d92"
SIM_AUDIT = "k5-g10-audit-20261212T062506Z-794d17ec"
CONFIGS = ("B10", "B7", "B6")
KEY, HOP, K = "kws10_primary_flat", 256, 10
WARMUP = 3
DRAWS, SEED = 2000, 20261203
MASK = 0xFFFFFFFF


def digest(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def bootstrap(values):
    """ADR-0024 §6: fresh generator with the seed, 2,000 whole-unit draws, 2.5/97.5 percentiles of draw medians."""
    draws = np.random.default_rng(SEED).choice(values, size=(DRAWS, len(values)))
    return [float(x) for x in np.quantile(np.median(draws, axis=1), [0.025, 0.975])]


def gap(a, b):
    return 0 < ((b - a) & MASK) < (1 << 31)


def audit_config(cfg, lines, manifest, bundle, reference):
    job_raw = (bundle / "job.json").read_bytes()
    job = json.loads(job_raw)
    names = ("fv2.bit", "fv2.hwh", "imem.hex", "dmem.hex", "scratch.hex", "stream.bin", "fv2_host_g10.py", "job.json")
    identities = {name: digest(bundle / name) for name in names}
    require(identities == manifest["sha256"] and identities["fv2.bit"] == BIT_SHA
            and manifest["build_result"]["bit_sha256"] == BIT_SHA and manifest["cfg"] == cfg
            and manifest["model"] == KEY and manifest["model_sha256"] == MODEL_SHA, f"{cfg}: bundle identity mismatch")
    cand = int(next(g.split(":")[1] for g in manifest["build_result"]["generics"] if g.startswith("CAND_ID:")))
    require((job["hop"], job["K"], job["fw"]) == (HOP, K, K + 6) and len(job["segments"]) == 30, f"{cfg}: job shape")
    b6 = cfg == "B6"
    require(job.get("terminal_f3", False) is b6, f"{cfg}: terminal stamp flag")
    entries = [json.loads(line) for line in lines]
    begin, mmio, end = entries[0], entries[1], entries[-1]
    require(begin["t"] == "begin" and begin["host"] == "pynq" and begin["job"] == job
            and begin["sha256"] == identities and begin["job_sha256"] == identities["job.json"]
            and begin["regs"]["id"] == 0xF2B00100 and begin["regs"]["cand"] == cand
            and abs(begin["fclk0_mhz"] - manifest["build_result"]["actual_mhz"]) < 0.01, f"{cfg}: board identity")
    require(mmio == {"t": "mmio_check", "ok": True, "in_pushed": 1, "in_level": 1}, f"{cfg}: MMIO self-check")
    require(end["t"] == "end" and end["ok"] is True, f"{cfg}: end witness")
    body = entries[2:-1]
    units, cursor, hops_total = {}, 0, 0
    for si, (unit, start, count, nh) in enumerate(job["segments"]):
        frames = body[cursor:cursor + nh]
        seg_end = body[cursor + nh]
        cursor += nh + 1
        expected = reference[unit]
        require(len(frames) == nh == len(expected), f"{cfg} {unit}: hop count")
        crc, previous, l2 = 0, None, []
        for h, row in enumerate(frames):
            words, ts = row["words"], row["ts"]
            require(row["t"] == "hop" and (row["seg"], row["unit"], row["hop_index"]) == (si, unit, h)
                    and len(words) == len(ts) == K + 6 and all(0 <= v <= MASK for v in words + ts),
                    f"{cfg} {unit} hop {h}: frame shape")
            require((words[0], words[K + 3]) == (0xF3000000 | h, 0xF4000000 | h), f"{cfg} {unit} hop {h}: markers")
            require(tuple(words[1:K + 3]) == expected[h], f"{cfg} {unit} hop {h}: logits or class differ from oracle")
            chain = ts if previous is None else [previous, *ts]
            require(all(gap(a, b) for a, b in zip(chain, chain[1:])), f"{cfg} {unit} hop {h}: timestamp order")
            l2.append((ts[K + 2] - ts[0]) & MASK)
            crc = crc32(b"".join(w.to_bytes(4, "little") for w in words), crc)
            previous = ts[-1]
        terminal = seg_end["terminal"]
        if b6:
            require(terminal is not None and terminal["word"] == 0xF3000000 | nh and gap(previous, terminal["ts"]),
                    f"{cfg} {unit}: terminal stamp")
            crc = crc32(terminal["word"].to_bytes(4, "little"), crc)
        else:
            require(terminal is None, f"{cfg} {unit}: unexpected terminal stamp")
        out_words = nh * (K + 6) + int(b6)
        require(seg_end["t"] == "seg_end" and (seg_end["seg"], seg_end["unit"], seg_end["hops"]) == (si, unit, nh)
                and seg_end["boot_ok"] is True and seg_end["error"] is None and seg_end["partial"] == []
                and seg_end["hw_crc"] == seg_end["host_crc"] == f"{crc:08x}"
                and seg_end["hw_count"] == seg_end["drained_words"] == out_words
                and seg_end["hw_pushed"] == seg_end["hw_consumed"] == seg_end["sent_words"] == count
                and int(seg_end["status"], 16) & 0xE0 == 0, f"{cfg} {unit}: CRC, counters or boot")
        units[unit] = l2
        hops_total += nh
    require(cursor == len(body), f"{cfg}: records after the last segment")
    return units, hops_total, identities


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--hardware", type=Path, required=True)
    parser.add_argument("--data", type=Path, required=True, help="hardware data folder (bundles and held-out WAVs)")
    args = parser.parse_args()
    sums = {name.lstrip("*").removeprefix("./"): value for value, name in
            (line.split(maxsplit=1) for line in hardware_blob(args.hardware, PIN, RUN + "SHA256SUMS").decode().splitlines())}

    def committed(name):
        raw = hardware_blob(args.hardware, PIN, RUN + name)
        require(sha256(raw).hexdigest() == sums[name], f"committed hash mismatch: {name}")
        return raw

    model_raw = hardware_blob(args.hardware, PIN, MODEL)
    require(sha256(model_raw).hexdigest() == MODEL_SHA, "frozen model mismatch")
    model = json.loads(model_raw)
    require(model["arch"]["head"] == "flat" and len(model["fc2"]["bias"]) == K, "unexpected model")

    bundles = args.data / "derived/board/bundles_g10"
    stream_bundle = bundles / "B10_K4_50_primary"
    job = json.loads((stream_bundle / "job.json").read_bytes())
    stream = np.fromfile(stream_bundle / "stream.bin", dtype=np.int8)
    held_out = verify_held_out_source(args.data, model, stream)
    oracle_job = {"hop": HOP, "segments": [[start * 4 // HOP, nh] for _, start, count, nh in job["segments"]]}
    require(all(count * 4 == nh * HOP for _, _, count, nh in job["segments"]), "B10 stream is not one hop per 256 B")
    computed = independently_compute(model, stream.astype(np.int64), oracle_job)
    reference = {unit: computed[start * 4 // HOP] for unit, start, _, _ in job["segments"]}

    sim_folder = ROOT / "evidence" / SIM_AUDIT
    sim_receipt = json.loads((sim_folder / "receipt.json").read_text(encoding="utf-8"))
    sim_tar = (sim_folder / "records.tar.gz").read_bytes()
    require(sha256(sim_tar).hexdigest() == sim_receipt["files_sha256"]["records.tar.gz"], "SIM archive hash mismatch")
    sim = {}
    with tarfile.open(fileobj=io.BytesIO(sim_tar), mode="r:gz") as tar:
        for cfg in ("B10", "B7"):
            for unit, *_ in job["segments"]:
                record = json.load(tar.extractfile(f"runs/{cfg}_{KEY}_{HOP}_{unit}.json"))
                require((record["status"], record["exact"]) == ("OK", True), f"SIM {cfg} {unit} not OK")
                sim[cfg, unit] = record["l2"]

    results, l2 = {}, {}
    for cfg in CONFIGS:
        manifest = json.loads(committed(f"{cfg}/manifest.json"))
        lines = committed(f"{cfg}/receipts.jsonl").decode().splitlines()
        units, hops, identities = audit_config(cfg, lines, manifest, bundles / f"{cfg}_K4_50_primary", reference)
        entry = {"units": len(units), "hops_exact": hops, "receipts_sha256": sums[f"{cfg}/receipts.jsonl"],
                 "bundle_sha256": identities}
        if cfg != "B6":
            equal = sum(a == b for unit, values in units.items() for a, b in zip(values, sim[cfg, unit]))
            require(all(len(values) == len(sim[cfg, unit]) for unit, values in units.items()), f"{cfg}: SIM hop count")
            entry.update(sim_l2_equal=equal, sim_l2_differing=hops - equal,
                         warm_l2_median=statistics.median(v for values in units.values() for v in values[WARMUP:]))
            l2[cfg] = units
        else:
            entry["l2_host_limited"] = True
        results[cfg] = entry

    roster = [unit for unit, *_ in job["segments"]]
    ratios = [statistics.median(l2["B7"][u][WARMUP:]) / statistics.median(l2["B10"][u][WARMUP:]) for u in sorted(roster)]
    own = {"median": statistics.median(ratios), "ci95": bootstrap(ratios), "n_units": len(roster), "n_ok": len(ratios)}
    claimed = json.loads(committed("pair_B7_B10.json"))
    pair_match = (claimed["median"] == own["median"] and claimed["ci95"] == own["ci95"]
                  and (claimed["n_units"], claimed["n_ok"]) == (own["n_units"], own["n_ok"]))
    problems = [f"{cfg}: {r['sim_l2_differing']} hops differ from SIM L2" for cfg, r in results.items()
                if r.get("sim_l2_differing")]
    if not pair_match:
        problems.append(f"pair differs: own {own}, hardware {claimed}")
    # R03 rule as in the SIM audit (run_g10_audit.py, from ADR-0024): B7/B10 >= 1.2 with the CI above 1.2.
    low, high = own["ci95"]
    verdict = ("SUPPORTED" if own["median"] >= 1.2 and low >= 1.2 else
               "INDETERMINATE" if low < 1.2 < high else "NOT_SUPPORTED")

    run = datetime.now(timezone.utc).strftime("k8-g10-board-audit-%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    out = ROOT / "evidence" / run
    out.mkdir()
    receipt = {"run_id": run, "exit": 0 if not problems else 1, "evidence_level": "BOARD_RECORD_REVIEW",
               "scope": "G10 primary cell on PYNQ-Z2 K4_50: independent recompute of recorded physical output and timing",
               "upstream_commit": PIN, "run_folder": RUN, "board": "PYNQ-Z2", "bit_sha256": BIT_SHA,
               "model_sha256": MODEL_SHA, "held_out_audio": held_out, "sim_source": SIM_AUDIT,
               "configs": results, "pair_B7_over_B10": own, "hardware_pair_matches": pair_match,
               "r03_on_board": verdict, "problems": problems,
               "method": "own oracle, CRC, counters and statistics; the hardware verifier and its outputs are not used",
               "software_sha256": {"tests/audit_g10_board.py": digest(Path(__file__)),
                                   "tests/audit_g8_board.py": digest(Path(__file__).with_name("audit_g8_board.py"))},
               "files_sha256": {}}
    (out / "audit.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8", newline="\n")
    receipt["files_sha256"]["audit.json"] = digest(out / "audit.json")
    (out / "receipt.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(run, json.dumps({"problems": problems, "pair": own, "r03": verdict}))
    return 0 if not problems else 1


if __name__ == "__main__":
    raise SystemExit(main())
