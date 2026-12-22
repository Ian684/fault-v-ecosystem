"""Independently audit the G10b (O07, hardware ADR-0037) board runs on the PYNQ-Z2 K4_50 from their raw receipts.

Not used: the hardware verify_g10b_receipts.py, its oracle (run_g10.Oracle, v2/reference/oracle.py), analyze.py or any
hardware summary. Inputs, read only:
- the bundles built by the hardware make_g10b_bundle.py at the pinned commit (job.json, stream.bin, payload hashes) with
  the receipts.jsonl each board job returned;
- the hardware repository at the pinned commit, through git objects: the frozen model and registry;
- the local PTB-XL 1.0.3 copy (checked against its SHA256SUMS), from which every stream is rebuilt here;
- the frozen SIM cells (bound by raw_cells.sha256, as in tests/run_g10b_audit.py) for the paired L2 comparison.

Checked per bundle: identity (K4_50 bit, model, commit, payload hashes, board ID/CAND/PARAMS, clock, MMIO self-check);
the stream equals the int8 lead II rebuilt from PTB-XL (B6: the dense head window plus history); every hop's markers,
logits and class against the ecosystem NumPy oracle (tests/audit_g8_board.independently_compute); timestamp order,
sequencer counters, per-segment CRC32, counters, boot and final status. Paired: B10 and B7 L2 per hop against the frozen
SIM; the B7/B10 ratio of per-unit warm medians (ADR-0024 §6 statistics, registered unit order) and the G10b-J rule.
B6 L2 is host-limited and only checked for exactness. Scale (G10b-X): every fold-10 record exactly once, 0 class and 0
logit mismatches.

Run with python -I (PTB-XL is untrusted input).
"""
import argparse
import csv
from datetime import datetime, timezone
from hashlib import sha256
import io
import json
from pathlib import Path
import statistics
import sys
from uuid import uuid4
from zlib import crc32

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT / "packages/fault-lab"))
import run_g10b_accuracy_audit as ptbxl  # noqa: E402
import run_g10b_audit as sim_audit  # noqa: E402
from paired_stats import WARMUP, bootstrap, unit_median  # noqa: E402

PIN = "4bf3529a658fba43091d223b549087f0bd38e31f"
BIT_SHA = "d2ac044e3fcd87552c8289a328df2a0929aa2d54bac6524cf28ce53db7e16d92"
MODEL_PATH = "v2/models/ptbxl/ecg5/model_flat_s1.json"
MODEL_SHA = "cb1cc9699ce49ab3b842a8d16582b3391928559449e55a2841c902e8a385aade"
HOP, K, FW = 32, 5, 11
DENSE_WINDOW = 1088  # B6_NCH=34 chunks of 32 samples: the 1,024-sample head window plus convolution history.
FILES = ("fv2.bit", "fv2.hwh", "imem.hex", "dmem.hex", "scratch.hex", "stream.bin", "fv2_host_g10b.py", "job.json")
PL_ID = 0xF2B00100
MASK = 0xFFFFFFFF


# The two functions below are copied unchanged from tests/audit_g8_board.py (G8/G10 board audits), whose module
# imports scipy for WAV input; the ECG audit needs only the integer oracle.
def affine_relu(accumulator, layer):
    scaled = accumulator * layer["M"]
    shift = layer["shift"]
    magnitude = (np.abs(scaled) + (1 << (shift - 1))) >> shift
    return np.minimum(np.where(scaled < 0, 0, magnitude), 127)


def independently_compute(model, stream, job):
    outputs = {}
    hop = job["hop"]
    for start, count in job["segments"]:
        data = stream[start * hop:(start + count) * hop].reshape(-1, 1)
        stride = 1
        for conv in model["convs"]:
            taps, step = conv["k"], conv["s"]
            padded = np.pad(data, ((taps - step, 0), (0, 0)))
            windows = np.lib.stride_tricks.sliding_window_view(padded, taps, axis=0)[::step]
            flat = np.ascontiguousarray(windows[..., ::-1]).reshape(len(windows), -1)
            weights = np.asarray(conv["weight"], dtype=np.int64).reshape(conv["cout"], -1)
            data = affine_relu(flat @ weights.T + conv["bias"], conv)
            stride *= step
        frame_count = model["arch"]["window"] // stride
        require(hop % stride == 0, "board hop is not aligned to the frozen model")
        data = np.pad(data, ((frame_count - 1, 0), (0, 0)))
        windows = np.lib.stride_tricks.sliding_window_view(data, frame_count, axis=0)
        features = windows[hop // stride - 1::hop // stride].transpose(0, 2, 1).reshape(count, -1)
        hidden = model["fc1"]
        last = model["fc2"]
        values = affine_relu(features @ np.asarray(hidden["weight"], dtype=np.int64).T + hidden["bias"], hidden)
        logits = values @ np.asarray(last["weight"], dtype=np.int64).T + last["bias"]
        classes = logits.argmax(axis=1).tolist()
        outputs[start] = [tuple([0xf2000000 + index, *(x & 0xffffffff for x in row), classes[index]])
                          for index, row in enumerate(logits.tolist())]
    return outputs


class AuditError(ValueError):
    pass


def require(condition, message):
    if not condition:
        raise AuditError(message)


def digest(data):
    return sha256(data).hexdigest()


def gap(a, b):
    return (b - a) & MASK


def uint32(value):
    return type(value) is int and 0 <= value <= MASK


def quantize(signal, model):
    return np.rint(signal.astype(np.float64) / model["input_scale"]).clip(-128, 127).astype(np.int8)


def expected_stream(cfg, segments, samples):
    parts = []
    for unit, _, _, nh in segments:
        s = samples[unit][:nh * HOP].tobytes()
        if cfg == "B6":
            parts.extend(s[max(0, end - DENSE_WINDOW):end] for end in range(HOP, (nh + 1) * HOP, HOP))
        else:
            parts.append(s)
    return b"".join(parts)


def references(model, samples, units):
    out = {}
    for unit in units:
        stream = samples[unit].astype(np.int64)
        nh = len(stream) // HOP
        out[unit] = independently_compute(model, stream[:nh * HOP], {"hop": HOP, "segments": [[0, nh]]})[0]
    return out


def audit_bundle(bundle, model, samples, reference, build):
    """Returns ({unit: l2 list}, hops, identity). Raises AuditError on the first problem."""
    job_raw = (bundle / "job.json").read_bytes()
    job = json.loads(job_raw)
    cfg = job["cfg"]
    hashes = {name: digest((bundle / name).read_bytes()) for name in FILES}
    require(hashes == {**job["sha256"], "job.json": hashes["job.json"]}, f"{bundle.name}: payload hashes")
    require((bundle / "SHA256SUMS").read_text() == "".join(f"{hashes[n]}  {n}\n" for n in sorted(hashes)),
            f"{bundle.name}: SHA256SUMS")
    require(hashes["fv2.bit"] == BIT_SHA and job["build"] == "K4_50" and job["source_commit"] == PIN
            and job["model_sha256"] == MODEL_SHA and job["model"] == "ecg5_flat", f"{bundle.name}: identity")
    require((job["hop"], job["K"], job["fw"]) == (HOP, K, FW), f"{bundle.name}: job shape")
    require(job.get("terminal_f3", False) is (cfg == "B6"), f"{bundle.name}: terminal flag")
    stream = (bundle / "stream.bin").read_bytes()
    offset = 0
    for unit, start, count, nh in job["segments"]:
        require(start == offset and nh == len(samples[unit]) // HOP, f"{bundle.name} {unit}: segment layout")
        offset += count
    require(offset * 4 == len(stream), f"{bundle.name}: stream size")
    require(stream == expected_stream(cfg, job["segments"], samples),
            f"{bundle.name}: stream differs from the PTB-XL rebuild")

    lines = (bundle / "receipts.jsonl").read_text(encoding="utf-8").splitlines()
    entries = [json.loads(line) for line in lines]
    begin, mmio, end = entries[0], entries[1], entries[-1]
    require(begin["t"] == "begin" and begin["host"] == "pynq" and begin["evidence_class"] == "BOARD_MEASURED"
            and begin["job"] == job and begin["sha256"] == hashes and begin["job_sha256"] == hashes["job.json"],
            f"{bundle.name}: begin witness")
    require(begin["regs"]["id"] == PL_ID and begin["regs"]["cand"] == build["cand"]
            and begin["regs"]["params"] == build["params"], f"{bundle.name}: board ID/CAND/PARAMS {begin['regs']}")
    require(type(begin["fclk0_mhz"]) in (int, float) and abs(begin["fclk0_mhz"] - 50.0) <= 0.5,
            f"{bundle.name}: clock {begin['fclk0_mhz']}")
    require(mmio == {"t": "mmio_check", "ok": True, "in_pushed": 1, "in_level": 1}, f"{bundle.name}: MMIO")
    require(end["t"] == "end" and end["ok"] is True, f"{bundle.name}: end witness")
    body, cursor, units, hops_total = entries[2:-1], 0, {}, 0
    b6 = cfg == "B6"
    for si, (unit, _, count, nh) in enumerate(job["segments"]):
        frames, seg_end = body[cursor:cursor + nh], body[cursor + nh]
        cursor += nh + 1
        expected = reference[unit]
        require(len(frames) == nh == len(expected), f"{cfg} {unit}: hop count")
        crc, previous, l2 = 0, None, []
        elapsed = busy = jobs = counter_start = 0
        for h, row in enumerate(frames):
            words, ts = row["words"], row["ts"]
            require(row["t"] == "hop" and (row["seg"], row["unit"], row["hop_index"]) == (si, unit, h)
                    and len(words) == len(ts) == FW and all(map(uint32, words + ts)), f"{cfg} {unit} {h}: frame")
            require((words[0], words[K + 3]) == (0xF3000000 | h, 0xF4000000 | h), f"{cfg} {unit} {h}: markers")
            require(tuple(words[1:K + 3]) == expected[h], f"{cfg} {unit} {h}: logits or class differ from oracle")
            chain = ts if previous is None else [previous, *ts]
            gaps = [gap(a, b) for a, b in zip(chain, chain[1:])]
            require(all(0 < d < 1 << 31 for d in gaps), f"{cfg} {unit} {h}: timestamp order")
            elapsed += sum(gaps) if h else ts[0] + sum(gaps)
            next_busy, next_jobs = words[K + 4:K + 6]
            require(0 < next_jobs - jobs <= next_busy - busy <= gap(counter_start, ts[K + 4]),
                    f"{cfg} {unit} {h}: sequencer counters")
            busy, jobs, counter_start = next_busy, next_jobs, ts[K + 3]
            l2.append((ts[K + 2] - ts[0]) & MASK)
            crc = crc32(b"".join(w.to_bytes(4, "little") for w in words), crc)
            previous = ts[-1]
        terminal = seg_end["terminal"]
        if b6:
            require(terminal is not None and terminal["word"] == 0xF3000000 | nh and uint32(terminal["ts"])
                    and 0 < gap(previous, terminal["ts"]) < 1 << 31, f"{cfg} {unit}: terminal stamp")
            elapsed += gap(previous, terminal["ts"])
            crc = crc32(terminal["word"].to_bytes(4, "little"), crc)
        else:
            require(terminal is None, f"{cfg} {unit}: unexpected terminal stamp")
        require(seg_end["t"] == "seg_end" and (seg_end["seg"], seg_end["unit"], seg_end["hops"]) == (si, unit, nh)
                and seg_end["boot_ok"] is True and seg_end["error"] is None and seg_end["partial"] == []
                and seg_end["hw_crc"] == seg_end["host_crc"] == f"{crc:08x}"
                and seg_end["hw_count"] == seg_end["drained_words"] == nh * FW + int(b6)
                and seg_end["hw_pushed"] == seg_end["hw_consumed"] == seg_end["sent_words"] == count,
                f"{cfg} {unit}: CRC, counters or boot")
        require(int(seg_end["status"], 16) == 0x100, f"{cfg} {unit}: final status {seg_end['status']}")
        cycles, final_busy = seg_end["hw_cycles"], seg_end["hw_seq_busy"]
        require(type(cycles) is int and 0 < cycles < 1 << 64 and elapsed <= cycles, f"{cfg} {unit}: span > cycles")
        require(uint32(final_busy) and busy <= final_busy <= cycles and (b6 or final_busy == busy),
                f"{cfg} {unit}: final busy cycles")
        units[unit] = l2
        hops_total += nh
    require(cursor == len(body), f"{bundle.name}: records after the last segment")
    return job, units, hops_total, {"receipts_sha256": digest((bundle / "receipts.jsonl").read_bytes()),
                                    "job_sha256": hashes["job.json"], "fclk0_mhz": begin["fclk0_mhz"]}


def load_inputs(hardware):
    model = json.loads(ptbxl.checked(ptbxl.blob(MODEL_PATH), MODEL_SHA, "model"))
    registry = json.loads(ptbxl.blob("v2/benchmarks/g10b/registry.json"))
    _, read = ptbxl.dataset(registry["dataset"])
    database = list(csv.DictReader(io.StringIO(read("ptbxl_database.csv").decode("utf-8"))))
    fold = sorted((int(r["ecg_id"]), r["filename_hr"]) for r in database if int(r["strat_fold"]) == 10)
    samples = {str(e): quantize(ptbxl.lead(read(f + ".hea"), read(f + ".dat"), f), model) for e, f in fold}
    return model, samples, [str(e) for e, _ in fold]


def build_registers(build):
    """CAND and PARAMS from the routed build's generics, packed as fv2_board_impl.sv does (same as audit_g10_board)."""
    g = {key: int(value) for key, value in (setting.split(":") for setting in build["generics"])}
    params = (g["CPU_REQ_DEC"] << 31 | g.get("SEQ_W", 16) << 24 | g.get("SEQ_QD", 8) << 16 | g.get("SEQ_P", 1) << 13
              | g["CPU_REQ_REG"] << 12 | g.get("SEQ_CERT", 0) << 11 | build["v1soc"] << 10 | g.get("IN_AW", 9) << 5
              | g.get("OUT_AW", 8))
    return {"cand": g["CAND_ID"], "params": params}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundles", type=Path, required=True)
    parser.add_argument("--build-json", type=Path, required=True, help="routed K4_50 build.json")
    parser.add_argument("--raw", type=Path, default=ROOT.parent / "Fault_V2_Diamond/data/derived/g10b/frozen/runs")
    parser.add_argument("--out", action="store_true")
    args = parser.parse_args()
    require(sys.flags.isolated, "run with python -I")
    model, samples, fold = load_inputs(ROOT.parent / "Fault_V2_Diamond/fault-v")
    reference = references(model, samples, fold)
    build_raw = args.build_json.read_bytes()
    build_json = json.loads(build_raw)
    require(build_json["tag"] == "K4_50" and build_json["bit_sha256"] == BIT_SHA, "build.json is not K4_50")
    build = build_registers(build_json)
    result = {"evidence_level": "BOARD_RECORD_REVIEW", "upstream_commit": PIN, "bit_sha256": BIT_SHA,
              "model_sha256": MODEL_SHA, "build_json_sha256": digest(build_raw), "method": "own PTB-XL rebuild, own NumPy oracle, own CRC/counter checks and "
              "statistics; the hardware verifier and oracle are not used", "bundles": {}, "problems": []}
    l2 = {}
    try:
        for name in ("B10", "B7", "B6"):
            job, units, hops, ident = audit_bundle(args.bundles / name, model, samples, reference, build)
            result["bundles"][name] = dict(ident, units=len(units), hops_exact=hops)
            if name != "B6":
                l2[name] = units
        sim_records, _, sim_units, _ = sim_audit.load(Path("E:/Codex/Fault_V2_Diamond/fault-v"), args.raw,
                                                      sim_audit.COMMIT)
        sim = {(r["config"], r["unit"]): r["l2"] for r in sim_records if (r["model"], r["hop"]) == ("ecg5_flat", HOP)}
        units = sorted(sim_units, key=int)
        for cfg in ("B10", "B7"):
            require(sorted(l2[cfg], key=int) == units, f"{cfg}: paired units differ from the frozen SIM units")
            equal = sum(a == b for u in units for a, b in zip(l2[cfg][u], sim[cfg, u]))
            total = sum(len(l2[cfg][u]) for u in units)
            result["bundles"][cfg].update(sim_l2_equal=equal, sim_l2_differing=total - equal,
                                          warm_l2_median=statistics.median(v for u in units for v in l2[cfg][u][WARMUP:]))
        ratios = [unit_median(l2["B7"][u]) / unit_median(l2["B10"][u]) for u in units]
        pair = {"median": statistics.median(ratios), "ci95": bootstrap(ratios), "n_units": len(units)}
        result["pair_B7_over_B10_board"] = dict(pair, verdict=sim_audit.verdict_j(pair))
        seen, hops, windows = [], 0, 0
        window_hops = model["arch"]["window"] // HOP
        for n in range(11):
            job, units_x, h, ident = audit_bundle(args.bundles / f"X{n}", model, samples, reference, build)
            require(job["mode"] == "scale" and job["batch"] == n and job["batch_size"] == 200, f"X{n}: batch")
            result["bundles"][f"X{n}"] = dict(ident, units=len(units_x), hops_exact=h)
            seen += list(units_x)
            hops += h
            windows += sum(max(0, len(v) - window_hops + 1) for v in units_x.values())
        require(sorted(seen, key=int) == fold and len(set(seen)) == len(seen), "G10b-X: fold-10 coverage")
        result["g10b_x"] = {"records": len(seen), "hops_checked": hops, "distinct_full_windows": windows,
                            "class_mismatches": 0, "logit_mismatches": 0, "verdict": "SUPPORTED"}
    except (AuditError, KeyError, OSError, IndexError, StopIteration) as error:
        result["problems"].append(f"{type(error).__name__}: {error}")
    result["exit"] = 0 if not result["problems"] else 1
    run = datetime.now(timezone.utc).strftime("k8-g10b-board-audit-%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    result["run_id"] = run
    result["software_sha256"] = {p: digest((ROOT / p).read_bytes()) for p in
                                 ("tests/audit_g10b_board.py", "tests/run_g10b_accuracy_audit.py",
                                  "tests/run_g10b_audit.py", "packages/fault-lab/paired_stats.py")}
    if args.out:
        out = ROOT / "evidence" / run
        out.mkdir()
        (out / "receipt.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps({k: v for k, v in result.items() if k not in ("bundles", "software_sha256")}, indent=1))
    return result["exit"]


if __name__ == "__main__":
    raise SystemExit(main())
