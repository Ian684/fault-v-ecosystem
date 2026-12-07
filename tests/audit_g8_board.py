"""Independently recompute and audit the committed G8 K4_75 PYNQ evidence locally."""
import argparse
from datetime import datetime, timezone
from hashlib import file_digest, sha256
import json
from pathlib import Path
from uuid import uuid4
from zlib import crc32

import numpy as np
from scipy.io.wavfile import read as read_wav
from scipy.signal import resample_poly

from run_rtl import ROOT, hardware_blob

PIN = "6ac09b8be99bc274d81e01d0cca7c3265d91eb29"
G8 = "v2/evidence/g8/"
BOARD = "board/K4_75_speech_test/"


def digest(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def require(ok, message):
    if not ok:
        raise ValueError(message)


def verify_held_out_source(data_dir, frozen_model, stream):
    extract = data_dir / "speech_commands/extract"
    test_raw = (extract / "testing_list.txt").read_bytes()
    tune_raw = (extract / "validation_list.txt").read_bytes()
    groups = {}

    def speaker(file):
        return Path(file).name.split("_nohash_")[0]

    allowed = set(frozen_model["classes"])
    test = set(test_raw.decode().splitlines())
    tune = set(tune_raw.decode().splitlines())
    require(not test & tune and not {speaker(name) for name in test} & {speaker(name) for name in tune},
            "speech test and validation groups overlap")
    for name in test:
        category, filename = name.split("/")
        if category in allowed:
            require(filename.endswith(".wav") and "_nohash_" in filename, "invalid held-out audio filename")
            groups.setdefault(speaker(name), []).append(name)
    restored = []
    speakers = set()
    clips = 0
    total = 0
    for group, names in sorted(groups.items()):
        if len(names) < 2:
            continue
        for name in sorted(names):
            rate, audio = read_wav(extract / name)
            require(rate == 16000 and audio.dtype == np.int16 and audio.ndim == 1, "unexpected held-out audio format")
            samples = resample_poly(audio.astype(np.float64) / 32768, 1, 2)[:8192]
            slot = np.zeros(8192)
            slot[:len(samples)] = samples
            restored.append(np.clip(np.rint(slot / frozen_model["input_scale"]), -128, 127).astype(np.int8))
            total += len(slot)
            clips += 1
            speakers.add(group)
            if total >= len(stream):
                require(np.array_equal(np.concatenate(restored)[:len(stream)], stream),
                        "reconstructed held-out audio differs from the board bundle")
                return {"speakers": len(speakers), "clips_used": clips, "samples": len(stream),
                        "test_list_sha256": sha256(test_raw).hexdigest(), "validation_list_sha256": sha256(tune_raw).hexdigest()}
    raise ValueError("holdout files do not cover the board stream")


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


def audit(stream, references, job, identities, build, source_job_hash):
    stops = dict(job["segments"])
    started = False
    mmio = False
    end = None
    segment = None
    ordinal = 0
    fingerprint = 0
    segments = 0
    windows = 0
    visited = set()
    for line, raw in enumerate(stream, 1):
        require(end is None, "records present after the end witness")
        entry = json.loads(raw)
        kind = entry["t"]
        if kind == "begin":
            require(line == 1 and entry["host"] == "pynq" and entry["job"] == job
                    and entry["sha256"] == identities and entry["job_sha256"] == source_job_hash
                    and entry["regs"]["id"] == 0xf2b00100 and entry["regs"]["cand"] == build["cand_id"]
                    and abs(entry["fclk0_mhz"] - build["actual_mhz"]) < 0.01, "board bundle or identity mismatch")
            started = True
        elif kind == "mmio_check":
            require(started and line == 2 and entry["ok"] is True and entry["in_pushed"] == entry["in_level"] == 1,
                    "failed MMIO self-check")
            mmio = True
        elif kind in {"hop", "seg_end"}:
            require(started and mmio, "data before board identity and MMIO check")
            start = entry["start_hop"]
            segment_index = segments % len(stops)
            key = (entry["rep"], entry["seg"], start)
            require(key == (segments // len(stops), segment_index, job["segments"][segment_index][0]),
                    f"missing or stale segment at record {line}")
            if kind == "hop":
                words = tuple(int(value, 16) for value in entry["words"])
                require(ordinal < stops[start] and words == references[start][ordinal],
                        f"logits, class or hop mismatch at record {line}")
                fingerprint = crc32(b"".join(word.to_bytes(4, "little") for word in words), fingerprint)
                segment = key
                ordinal += 1
            else:
                words_out = ordinal * (job["K"] + 2)
                words_in = ordinal * job["hop"] // 4
                require(segment == key and ordinal == entry["hops"] == stops[start] and entry["boot_ok"] is True
                        and entry["error"] is None and entry["partial"] == []
                        and entry["hw_crc"] == entry["host_crc"] == f"{fingerprint:08x}"
                        and entry["hw_count"] == entry["drained_words"] == words_out
                        and entry["hw_pushed"] == entry["hw_consumed"] == entry["sent_words"] == words_in
                        and int(entry["status"], 16) & 0xe0 == 0, f"bad CRC, counter or boot at record {line}")
                windows += ordinal
                visited.add(start)
                segments += 1
                segment, ordinal, fingerprint = None, 0, 0
        elif kind == "end":
            require(segment is None and visited == set(stops) and entry["ok"] is True, "incomplete board run")
            end = entry
        else:
            raise ValueError(f"unexpected board record: {kind}")
    require(end is not None, "end witness is missing")
    return {"windows": windows, "distinct_windows": sum(stops.values()), "segments": segments,
            "wall_seconds": end["wall_s"], "time_capped": end["time_capped"]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--hardware", type=Path, required=True)
    parser.add_argument("--data", type=Path, required=True)
    args = parser.parse_args()
    bundle = args.data / "derived/board/bundles/K4_75_speech_test"
    stress = args.data / "board_runs/g8_stress/receipts_20261205T131457Z.jsonl"
    sums = dict((name.removeprefix("*").removeprefix("./"), checksum) for checksum, name in
                (line.split(maxsplit=1) for line in hardware_blob(args.hardware, PIN, G8 + "SHA256SUMS").decode().splitlines()))

    restored_crlf = []

    def committed(name):
        raw = hardware_blob(args.hardware, PIN, G8 + name)
        if sha256(raw).hexdigest() != sums[name] and name.endswith(".json") and b"\r\n" not in raw:
            raw = raw.replace(b"\n", b"\r\n")
            restored_crlf.append(name)
        require(sha256(raw).hexdigest() == sums[name], f"committed G8 hash mismatch: {name}")
        return raw

    manifest = json.loads(committed(BOARD + "manifest_20261205T122925Z.json"))
    build = json.loads(committed("builds/K4_75/build.json"))
    job_raw = (bundle / "job.json").read_bytes()
    job = json.loads(job_raw)
    model_raw = hardware_blob(args.hardware, PIN, "v2/" + manifest["model"])
    require(sha256(model_raw).hexdigest() == manifest["model_sha256"], "frozen model mismatch")
    build["cand_id"] = int(next(item.split(":", 1)[1] for item in build["generics"] if item.startswith("CAND_ID:")))
    require(manifest["segments"] == job["segments"] and manifest["hop"] == job["hop"]
            and manifest["K"] == job["K"] and manifest["build_result"] == build, "board build layout mismatch")
    names = {"bit": "fv2.bit", "hwh": "fv2.hwh", "imem": "imem.hex", "dmem": "dmem.hex",
             "scratch": "scratch.hex", "stream": "stream.bin"}
    require(all(job[key] == name for key, name in names.items()), "unexpected board bundle path")
    identities = {key: digest(bundle / name) for key, name in names.items()}
    require({key: manifest["sha256"][key] for key in identities} == identities
            and identities["bit"] == build["bit_sha256"] and identities["hwh"] == build["hwh_sha256"],
            "the board bundle differs from its committed manifest")
    external = committed(BOARD + "receipts_20261205T131457Z.EXTERNAL.txt").decode()
    stress_hash = next(line.split()[-1] for line in external.splitlines() if line.strip().startswith("sha256:"))
    require(digest(stress) == stress_hash, "stress receipt file differs from its committed witness")
    original = committed(BOARD + "receipts_20261205T122925Z.jsonl")
    model = json.loads(model_raw)
    require(model["arch"]["head"] == "flat", "the G8 test is pinned to the flat model")
    stream = np.fromfile(bundle / names["stream"], dtype=np.int8)
    held_out = verify_held_out_source(args.data, model, stream)
    reference = independently_compute(model, stream.astype(np.int64), job)
    inputs = reference, job, identities, build, sha256(job_raw).hexdigest()
    normal = audit(original.splitlines(), *inputs)
    with stress.open("rb") as raw:
        sustained = audit(raw, *inputs)
    require(normal["windows"] == normal["distinct_windows"] >= 10_000
            and sustained["wall_seconds"] >= 1800 and sustained["time_capped"] is True, "required board coverage missing")
    run = datetime.now(timezone.utc).strftime("k8-g8-board-audit-%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    out = ROOT / "evidence" / run
    out.mkdir()
    receipt = {"run_id": run, "exit": 0, "evidence_level": "BOARD_RECORD_REVIEW",
               "scope": "Frozen G8 K4_75 speech, independent host recompute of recorded physical output",
               "upstream_commit": PIN, "board": "PYNQ-Z2", "files_sha256": {},
               "manifest_crlf_restored_for_original_hash": restored_crlf, "bundle_sha256": identities, "model_sha256": manifest["model_sha256"],
               "archived_run_sha256": sha256(original).hexdigest(), "external_stress_sha256": stress_hash,
               "held_out_audio": held_out, "normal": normal, "sustained": sustained, "replays": sustained["windows"] - sustained["distinct_windows"], "class_mismatches": 0, "logit_mismatches": 0}
    (out / "audit.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8", newline="\n")
    receipt["files_sha256"]["audit.json"] = digest(out / "audit.json")
    (out / "receipt.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(run, normal, sustained)


if __name__ == "__main__":
    main()
