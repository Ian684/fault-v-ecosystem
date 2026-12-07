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
from run_nn_scalar import View32, bind, views, Quant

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
        validation = (dataset_dir / "validation_list.txt").read_text(encoding="utf-8").splitlines()
        tune = set(validation)
        tune.difference_update((dataset_dir / "testing_list.txt").read_text(encoding="utf-8").splitlines())
        ordered = sorted(tune)
        files = [name for label in loader.CLASSES for name in ordered
                 if name.startswith(label + "/")][:2]
        if len(files) != 2:
            raise ValueError("pinned speech tune split has fewer than two selected inputs")
        signal = np.concatenate([loader.load_clip(name) for name in files])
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
    loaded = ct.CDLL(str(library))
    invoke = loaded.fv_native_run
    i8, i32, size = ct.c_int8, ct.c_int32, ct.c_size_t
    invoke.argtypes = [ct.POINTER(i8), size, ct.POINTER(i8), size, ct.POINTER(i32), size, ct.POINTER(size)]
    invoke.restype = ct.c_int
    plan = ir["lowering"]
    work = (i8 * plan["workspace_bytes"])()
    values = (i32 * len(ir["classes"]))()
    index = size()
    window, stride = ir["input_window"], ir["stride"]
    results = []
    counts = (window,) if args.tune_receipt else (window, window + stride, window + 3 * stride, window)
    for count in counts:
        expected = oracle.window(samples, count - 1)
        result = invoke((i8 * count)(*samples[:count]), count, work, len(work), values, len(values), ct.byref(index))
        if result or list(values) != expected["logits"] or index.value != expected["cls"]:
            raise ValueError(f"compiled stream differs from independent oracle at sample {count}")
        rings = compare_rings(oracle, samples, count, np.ctypeslib.as_array(work), ir, expected["frames"])
        results.append({"samples": count, "input_sha256": sha(samples[:count].astype(np.int8).tobytes()),
                        "logits": list(values), "class": index.value,
                        "activation_rings": rings})
    if ir["head"] == "flat":
        # Exercise the public kernels separately from FaultCC's generated implementation.
        expected = oracle.window(samples, window - 1)
        kernels = bind(loaded)
        activation = list(samples[:window])
        for layer in model["convs"]:
            taps, step = layer["k"], layer["s"]
            cin, cout = layer["cin"], layer["cout"]
            weights = [lane[tap] for filt in layer["weight"]
                       for tap in range(taps - 1, -1, -1) for lane in filt]
            padded = views([0] * ((taps - step) * cin) + activation)
            frames = len(activation) // (cin * step)
            output = views([0] * (frames * cout))
            bias = (i32 * cout)(*layer["bias"])
            if kernels["conv1d"](padded, cin, views(weights), taps, bias, cout, step, 0,
                                  Quant(layer["M"], layer["shift"], 0), output):
                raise ValueError("FaultNN convolution rejected a frozen model layer")
            relu = views([0] * output.length)
            if kernels["clamp"](output, 0, 127, relu):
                raise ValueError("FaultNN ReLU rejected a frozen model layer")
            activation = relu.data[:relu.length]
        if activation != expected["frames"].T.reshape(-1).tolist():
            raise ValueError("FaultNN full-model convolution frames differ from the oracle")
        head = model["fc1"]
        bias = (i32 * len(head["bias"]))(*head["bias"])
        hidden = views([0] * len(bias))
        if kernels["dense"](views(activation), views(sum(head["weight"], [])), bias, len(bias),
                             Quant(head["M"], head["shift"], 0), hidden.data):
            raise ValueError("FaultNN dense rejected the frozen flat head")
        relu = views([0] * hidden.length)
        if kernels["clamp"](hidden, 0, 127, relu) or relu.data[:relu.length] != expected["hidden"]:
            raise ValueError("FaultNN hidden activation differs from the oracle")
        logits = (i32 * len(values))()
        logit = i32()
        for lane, (weight, bias) in enumerate(zip(model["fc2"]["weight"], model["fc2"]["bias"], strict=True)):
            if kernels["dot"](relu, views(weight), bias, ct.byref(logit)):
                raise ValueError("FaultNN dot rejected the final frozen head")
            logits[lane] = logit.value
        if (kernels["argmax_i32"](View32(logits, len(logits)), ct.byref(index))
                or list(logits) != expected["logits"] or index.value != expected["cls"]):
            raise ValueError("FaultNN whole model differs from the independent oracle")
        results[0]["faultnn_public_kernels"] = {"frames": len(activation), "hidden": relu.length,
                                              "logits": list(logits), "class": index.value}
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
    cli.add_argument("--data", type=Path)
    cli.add_argument("--gcc", default="gcc")
    cli.add_argument("--domain", choices=FREEZES)
    cli.add_argument("--tune-receipt", type=Path, help="Reuse the exact first tune input stored by a prior native run")
    args = cli.parse_args()
    if (args.data is None) == (args.tune_receipt is None):
        cli.error("supply exactly one of --data and --tune-receipt")
    run_id = datetime.now(timezone.utc).strftime("k3-cc-native-%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    evidence = ROOT / "evidence" / run_id
    evidence.mkdir()
    local = ROOT / ".tooling" / run_id
    local.mkdir()
    report = {"run_id": run_id, "exit": 1, "scope": "Host C against pinned oracle on engineering tune inputs; no accuracy claim.",
              "models": {}}
    prior = json.loads(args.tune_receipt.read_bytes()) if args.tune_receipt else None
    if args.tune_receipt:
        report["tune_receipt_sha256"] = sha(args.tune_receipt.read_bytes())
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
            if prior is None:
                signal, inputs = tune_signal(domain, local, args, commit)
            for name, record in frozen["models"].items():
                folder = evidence / name
                folder.mkdir()
                model_path = local / f"{name}.json"
                model_sha = pin(args.hardware, commit, record["model"], model_path)
                if model_sha != record["model_sha256"]:
                    raise ValueError("frozen export hash changed")
                model = json.loads(model_path.read_bytes())
                if prior is None:
                    stream = np.clip(np.round(signal / model["input_scale"]), -128, 127).astype(np.int64)
                else:
                    reference = prior["models"][name]
                    saved = ROOT / ".tooling" / prior["run_id"] / f"{name}.int8"
                    payload = saved.read_bytes()
                    first = reference["cases"][0]
                    if (prior["exit"] != 0 or reference["commit"] != commit or reference["model_sha256"] != model_sha
                            or len(payload) != first["samples"] or sha(payload) != first["input_sha256"]):
                        raise ValueError("stored tune input does not match its prior verified model case")
                    stream = np.frombuffer(payload, dtype=np.int8).astype(np.int64)
                    inputs = reference["tune_file_sha256"]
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
