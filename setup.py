"""The wheel is the repository's fv.py with the files it reads, in one folder. FaultStudio and the evidence checks
need the whole repository, so they stay out."""
import json
from pathlib import Path

from setuptools import setup

ROOT = Path(__file__).resolve().parent
PACKAGES = ("fault-sim", "fault-sdk", "fault-nn", "fault-cc", "fault-os", "fault-debug")


def files():
    """fv.py checks every ACTIVE target against its decision and its pinned receipts, so they go along."""
    names = set()
    for target in json.loads((ROOT / "contracts/target.lock.json").read_bytes())["v2_targets"]:
        activation = target.get("activation")
        if activation:
            names.add(activation["adr"])
            names.update(f"evidence/{run}/receipt.json" for run in (activation["board_receipt"],
                                                                    *activation["rtl_receipts"]))
    folders = [ROOT / "contracts", ROOT / "examples", *(ROOT / "packages" / name for name in PACKAGES)]
    names.update(path.relative_to(ROOT).as_posix() for folder in folders for path in folder.rglob("*")
                 if path.is_file() and "__pycache__" not in path.parts)
    return sorted(names)


setup(packages=["fault_v"], package_dir={"fault_v": "."}, py_modules=[], package_data={"fault_v": files()},
      include_package_data=False)
