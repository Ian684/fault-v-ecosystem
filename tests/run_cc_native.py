"""Compile all four frozen networks and compare the native C path with the pinned oracle."""
import argparse
import ctypes as ct
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
from uuid import uuid4

import numpy as np

from run_rtl import ROOT, execute, hardware_blob, sha
from run_sdk_smoke import module_at

sys.path.insert(0, str(ROOT / "packages/fault-lab"))
from audit_frozen_requantization import FREEZES
from verify_speech_freeze import match_git_bytes


def pin(repo, commit, path, output):
    raw = hardware_blob(repo, commit, f"v2/{path}")
    output.write_bytes(raw)
    return sha(raw)


def tune_signal(domain, folder, args, commit):
    module_path = folder / f"{domain}_data.py"
    dataset_dir = args.data / ("speech_commands" if domain == "speech" else "paderborn") / "extract"
    if domain == "speech":
        identity = json.loads(hardware_blob(args.hardware, commit, "v2/models/manifests/speech_kws10.json"))
        for name, digest in identity["list_sha256"].items():
            if sha((dataset_dir / f"{name}_list.txt").read_bytes()) != digest:
                raise ValueError("speech split does not match the freeze")
        pin(args.hardware, commit, "models/speech_pilot/data.py", module_path)
        loader = module_at("native_speech_data", module_path)
        loader.DATA_DIR = str(dataset_dir)
        clips = loader.files("tune")[:2]
        signal = np.concatenate([loader.load_clip(name) for name, _ in clips])
        files = [name for name, _ in clips]
        identity = {name: sha((dataset_dir / name).read_bytes()) for name in files}
    else:
        frozen = json.loads(hardware_blob(args.hardware, commit, "v2/models/manifests/freeze_g1_pu.json"))
        split = "models/manifests/paderborn_pu3.json"
        manifest_path = folder / "paderborn_split.json"
        pin(args.hardware, commit, split, manifest_path)
        match_git_bytes(split, manifest_path.read_bytes(), frozen["code"][split])
        # The shared dataset routine caches resampled recordings in sorted file order.
        bearing = json.loads(manifest_path.read_bytes())["split"]["tune"][0]
        cache = dataset_dir.parent / "cache16k" / f"{bearing}.npz"
        with np.load(cache, allow_pickle=False) as saved:
            record = sorted((dataset_dir / bearing).glob("*.mat"))[0]
            if str(saved["names"][0]) != record.name:
                raise ValueError("bearing cache name does not match the tune recording")
            signal = saved["s0"]
        identity = {record.relative_to(dataset_dir).as_posix(): sha(record.read_bytes()),
                    cache.name: sha(cache.read_bytes())}
    return signal, identity


def compare_rings(oracle, source, count, work, ir, final_frames):
    def raw(first, last):
        values = np.zeros((1, last - first + 1), dtype=np.int64)
        if last >= 0:
            values[0, max(0, -first):] = source[max(first, 0):last + 1]
        return values

    def reference_layer(index, lower):
        return lambda first, last: oracle._layer(index, first, last, lower)

    offset = ir["lowering"]["ring_offsets"]
    advance = count
    previous = raw
    checked = []
    for index, layer in enumerate(ir["convs"]):
        previous = reference_layer(index, previous)
        advance //= layer["stride"]
        frames = ir["convs"][index + 1]["taps"] if index < 2 else ir["frames"]
        start = advance % frames
        base = offset[index + 1]
        ring = work[base:base + frames * layer["channels"]].reshape(frames, -1)
        chronological = np.concatenate((ring[start:], ring[:start])).T
        expected = previous(advance - frames, advance - 1) if index < 2 else final_frames
        if not np.array_equal(chronological, expected):
            raise ValueError(f"compiled layer {index + 1} history differs at sample {count}")
        checked.append({"values": chronological.size, "sha256": sha(chronological.astype(np.int8).tobytes())})
    return checked


def compare(folder, library, args, ir, model, source, oracle, samples):
    nn = ROOT / "packages/fault-nn"
    execute([args.gcc, "-O2", "-Wall", "-Wextra", "-Werror", "-shared", "-fPIC", "-I", str(nn),
             str(source), str(nn / "fault_nn.c"), "-o", str(library)], folder, "gcc")
    invoke = ct.CDLL(str(library)).fv_native_run
    i8, i32, size = ct.c_int8, ct.c_int32, ct.c_size_t
    invoke.argtypes = [ct.POINTER(i8), size, ct.POINTER(i8), size, ct.POINTER(i32), size, ct.POINTER(size)]
    invoke.restype = ct.c_int
    plan = ir["lowering"]
    work = (i8 * plan["workspace_bytes"])()
    values = (i32 * len(ir["classes"]))()
    index = size()
    window, stride = ir["input_window"], ir["stride"]
    results = []
    for count in (window, window + stride, window + 3 * stride, window):
        expected = oracle.window(samples, count - 1)
        result = invoke((i8 * count)(*samples[:count]), count, work, len(work), values, len(values), ct.byref(index))
        if result or list(values) != expected["logits"] or index.value != expected["cls"]:
            raise ValueError(f"compiled stream differs from independent oracle at sample {count}")
        rings = compare_rings(oracle, samples, count, np.ctypeslib.as_array(work), ir, expected["frames"])
        results.append({"samples": count, "input_sha256": sha(samples[:count].astype(np.int8).tobytes()),
                        "logits": list(values), "class": index.value,
                        "activation_rings": rings})
    short = (i8 * window)(*samples[:window])
    for count, capacity in ((window - 1, len(work)), (window, len(work) - 1)):
        if invoke(short, count, work, capacity, values, len(values), ct.byref(index)) == 0:
            raise ValueError("native runtime accepted invalid input alignment or scratch")
    del invoke
    for field, mutate in (("stride", lambda m: m["convs"][0].update(s=0)),
                          ("weight", lambda m: m["convs"][0]["weight"][0][0].__setitem__(0, 128)),
                          ("bound", lambda m: m["convs"][0]["bias"].__setitem__(0, 2**31 - 1))):
        bad = json.loads(json.dumps(model))
        mutate(bad)
        path = folder / f"bad_{field}.json"
        path.write_text(json.dumps(bad), encoding="utf-8")
        try:
            compiler = module_at("native_cc_negative", ROOT / "packages/fault-cc/native.py")
            compiler.import_model(path)
        except ValueError:
            pass
        else:
            raise ValueError(f"native compiler accepted invalid {field}")
        path.unlink()
    return results


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--hardware", type=Path, required=True)
    cli.add_argument("--data", type=Path, required=True)
    cli.add_argument("--gcc", default="gcc")
    cli.add_argument("--domain", choices=FREEZES)
    args = cli.parse_args()
    run_id = datetime.now(timezone.utc).strftime("k3-cc-native-%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    evidence = ROOT / "evidence" / run_id
    evidence.mkdir()
    local = ROOT / ".tooling" / run_id
    local.mkdir()
    report = {"run_id": run_id, "exit": 1, "scope": "Host C against pinned oracle on engineering tune inputs; no accuracy claim.",
              "models": {}}
    try:
        for domain, (commit, manifest) in FREEZES.items():
            if args.domain and domain != args.domain:
                continue
            oracle_path = local / f"{domain}_oracle.py"
            oracle_key = "reference/oracle.py"
            oracle_sha = pin(args.hardware, commit, oracle_key, oracle_path)
            frozen = json.loads(hardware_blob(args.hardware, commit, f"v2/models/manifests/{manifest}"))
            match_git_bytes(oracle_key, oracle_path.read_bytes(), frozen["code"][oracle_key])
            oracle_module = module_at(f"oracle_{domain}", oracle_path)
            signal, inputs = tune_signal(domain, local, args, commit)
            for name, record in frozen["models"].items():
                folder = evidence / name
                folder.mkdir()
                model_path = local / f"{name}.json"
                model_sha = pin(args.hardware, commit, record["model"], model_path)
                if model_sha != record["model_sha256"]:
                    raise ValueError("frozen export hash changed")
                model = json.loads(model_path.read_bytes())
                stream = np.clip(np.round(signal / model["input_scale"]), -128, 127).astype(np.int64)
                output = folder / "model.c"
                ir = json.loads(execute([sys.executable, "-B", str(ROOT / "fv.py"), "cc", "lower",
                                         str(model_path), "--format", "native", "--target", "fv1-asic-core",
                                         "--output", str(output)], folder, "lower"))
                library = local / (name + (".dll" if sys.platform == "win32" else ".so"))
                cases = compare(folder, library, args, ir, model, output, oracle_module.Oracle(model), stream)
                report["models"][name] = {"commit": commit, "model_sha256": model_sha, "tune_file_sha256": inputs,
                                          "source_sha256": sha(output.read_bytes()), "oracle_sha256": oracle_sha,
                                          "lowering": ir["lowering"], "cases": cases}
                count = ir["input_window"]
                (local / f"{name}.int8").write_bytes(stream[:count].astype(np.int8).tobytes())
        report["exit"] = 0
    except (OSError, RuntimeError, ValueError, KeyError) as error:
        report["error"] = str(error)
    report["files_sha256"] = {path.relative_to(evidence).as_posix(): sha(path.read_bytes())
                              for path in evidence.glob("*/*") if path.is_file()}
    (evidence / "receipt.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps({key: value for key, value in report.items() if key not in ("models", "files_sha256")}))
    return report["exit"]


if __name__ == "__main__":
    raise SystemExit(main())
