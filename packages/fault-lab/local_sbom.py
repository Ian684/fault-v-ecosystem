"""Capture a CycloneDX inventory of the local Python and browser dependencies."""
import argparse
import json
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[2]
METADATA = r"""
import importlib.metadata as metadata
import json
import platform
import sys

result = []
for name in sys.argv[1:]:
    record = metadata.metadata(name)
    result.append({"name": record["Name"], "version": record["Version"],
                   "license_expression": record.get("License-Expression"),
                   "license_name": (record.get("License") or "").splitlines()[0:1],
                   "license_files": record.get_all("License-File", [])})
print(json.dumps({"python": platform.python_version(), "dependencies": result}))
"""


def requirements(package):
    path = ROOT / "packages" / package / "requirements.txt"
    return dict(line.split("==", 1) for line in path.read_text(encoding="utf-8").splitlines() if line.strip())


def component(ecosystem, item, scope):
    name, version = item["name"], item["version"]
    identifier = f"pkg:{ecosystem}/{name.lower().replace('_', '-')}@{version.replace('+', '%2B')}"
    result = {"type": "library", "name": name, "version": version, "purl": identifier, "bom-ref": identifier,
              "properties": [{"name": "fault-v:scope", "value": scope}]}
    if expression := item.get("license_expression"):
        result["licenses"] = [{"expression": expression}]
    elif names := item.get("license_name"):
        result["licenses"] = [{"license": {"name": names[0]}}]
    for filename in item.get("license_files", []):
        result["properties"].append({"name": "fault-v:installed-license-file", "value": filename})
    return result


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    for name in ("compiler-python", "debug-python", "research-python", "browser-lock", "output"):
        cli.add_argument(f"--{name}", required=True, type=Path)
    args = cli.parse_args()
    components, environments = [], []
    for interpreter, scope, expected in (
        (args.compiler_python, "FaultCC pinned Python", requirements("fault-cc")),
        (args.debug_python, "FaultDebug pinned Python", requirements("fault-debug")),
        (args.research_python, "Local research Python", {name: None for name in ("numpy", "scipy", "torch")}),
    ):
        inventory = json.loads(subprocess.check_output([str(interpreter), "-B", "-c", METADATA, *expected]))
        for item in inventory["dependencies"]:
            wanted = expected[item["name"].lower()]
            if wanted is not None and item["version"] != wanted:
                raise ValueError(f"installed version differs from the package lock: {item['name']}")
            components.append(component("pypi", item, scope))
        environments.append({"name": "fault-v:python:" + scope, "value": inventory["python"]})
    browser = json.loads(args.browser_lock.read_bytes())["packages"]["node_modules/playwright-core"]
    components.append(component("npm", {"name": "playwright-core", "version": browser["version"],
                                        "license_expression": browser["license"]}, "Local browser QA lock"))
    references = [item["bom-ref"] for item in components]
    if len(references) != len(set(references)):
        raise ValueError("inventory contains duplicate package identities")
    inventory = {"bomFormat": "CycloneDX", "specVersion": "1.5", "version": 1,
                 "metadata": {"component": {"type": "application", "name": "Fault-V Ecosystem",
                                             "version": "unreleased"}, "properties": environments},
                 "components": sorted(components, key=lambda item: item["bom-ref"])}
    with args.output.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(inventory, stream, indent=2)
        stream.write("\n")
    if json.loads(args.output.read_bytes()) != inventory:
        raise ValueError("saved SBOM differs from the inventory")
    print(f"{len(components)} dependency identities captured")


if __name__ == "__main__":
    main()
