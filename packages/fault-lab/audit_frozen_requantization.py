"""Compare the frozen native multipliers with the bounded ONNX lowering."""
import argparse
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import subprocess
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[2]
FREEZES = {
    "speech": ("120ffe9a58783030d113740dbda75b5306bb59be", "freeze_g1.json"),
    "paderborn": ("5d4b26121a855261ff5aa2558f02530b460fa3eb", "freeze_g1_pu.json"),
}


def read_git(repo, commit, path):
    return subprocess.check_output(["git", "-C", str(repo), "show", f"{commit}:v2/{path}"])


def snapshot_layer(name, layer):
    multiplier, shift = layer["M"], layer["shift"]
    if not 0 < multiplier <= 32767 or not 0 <= shift <= 31:
        raise ValueError(f"invalid native quantization for {name}")
    factor = (multiplier & -multiplier).bit_length() - 1
    odd_numerator, reduced_shift = multiplier >> factor, shift - factor
    supported = odd_numerator == 1 and 0 <= reduced_shift <= 24
    return {"name": name, "multiplier": multiplier, "shift": shift,
            "reduced_numerator": odd_numerator, "reduced_shift": reduced_shift,
            "scale_in_current_onnx_subset": supported}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--hardware", type=Path, required=True)
    args = cli.parse_args()
    results = []
    for domain, (commit, manifest_name) in FREEZES.items():
        manifest = read_git(args.hardware, commit, f"models/manifests/{manifest_name}")
        for name, entry in json.loads(manifest)["models"].items():
            model_blob = read_git(args.hardware, commit, entry["model"])
            model_hash = sha256(model_blob).hexdigest()
            if model_hash != entry["model_sha256"]:
                raise ValueError(f"model differs from the frozen manifest: {name}")
            model = json.loads(model_blob)
            if model["format"] != "faultv2-int8-causal-conv1d-v0":
                raise ValueError(f"unexpected model format: {name}")
            layers = [snapshot_layer(f"conv{i}", layer) for i, layer in enumerate(model["convs"], 1)]
            layers.append(snapshot_layer("fc1", model["fc1"]))
            results.append({"domain": domain, "hardware_commit": commit, "model_name": name,
                            "manifest_sha256": sha256(manifest).hexdigest(), "model_sha256": model_hash,
                            "layers": layers})
    run_id = datetime.now(timezone.utc).strftime("k3-native-quant-%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    folder = ROOT / "evidence" / run_id
    folder.mkdir()
    receipt = {"run_id": run_id, "exit": 0,
               "scope": "Frozen model identity and exact scale representation only; no inference run or rounding equivalence claim.",
               "models": len(results), "requantization_layers": sum(len(item["layers"]) for item in results),
               "scales_in_current_onnx_subset": sum(layer["scale_in_current_onnx_subset"]
                                                   for item in results for layer in item["layers"]),
               "results": results}
    (folder / "receipt.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps({key: value for key, value in receipt.items() if key != "results"}, indent=2))


if __name__ == "__main__":
    main()
