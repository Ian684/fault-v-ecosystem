"""Write the online demo: flow.html with FaultSim, the time bound and the proof in the browser, as files for any web server.

  python packages/fault-studio/build_site.py OUTPUT_DIR
"""
import argparse
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import sys
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import fv  # noqa: E402

BOARD_RUN = "flow-board-20261223T144654Z-523e3cd7"         # the image that the demo runs, and its record on the board
BOARD_RECEIPT = "14479e300404f15dd83cdce60074732212e9ef0d211ff16545c7b86915c8743d"
SOURCE = "https://github.com/Ian684/fault-v-ecosystem"
MODULES = ["fv.py", "LICENSE", "packages/fault-studio/browser_flow.py",
           *(f"packages/fault-cc/{name}.py" for name in ("check_v2", "lower_v2", "native", "proof_terms", "prove_v2", "time_v2", "trained_onnx")),
           *(f"packages/fault-sim/{name}.py" for name in ("bus", "core", "custom", "seq_v2", "soc_v2", "v2_timed")), "packages/fault-nn/stream_v2.py"]


def tools():
    """flow-tools.zip: the modules at their places in the repository, and the image with its network. The same input gives the same bytes."""
    folder = ROOT / "evidence" / BOARD_RUN
    raw = (folder / "receipt.json").read_bytes()
    receipt = json.loads(raw)
    if sha256(raw).hexdigest() != BOARD_RECEIPT or receipt["verdict"] != "PASS":
        raise ValueError("the board receipt of the demo image has changed")
    files = {name: (ROOT / name).read_bytes().replace(b"\r\n", b"\n") for name in MODULES}
    for name in ("image.json", "load.hex", "network.json", "report.json"):
        data = (folder / name).read_bytes()
        if sha256(data).hexdigest() != receipt["files_sha256"][name]:
            raise ValueError(f"{name} differs from the board receipt")
        files[f"data/{name}"] = data
    files["data/manifest.json"] = json.dumps(fv.staged_v2_target(receipt["target"], False)[1]).encode()
    stream = BytesIO()
    with ZipFile(stream, "w", ZIP_DEFLATED) as archive:
        for name, data in sorted(files.items()):
            archive.writestr(ZipInfo(name, (1980, 1, 1, 0, 0, 0)), data, ZIP_DEFLATED)
    return stream.getvalue()


def build(output):
    output.mkdir(parents=True)
    dist = Path(__file__).resolve().parent / "dist"
    page = (dist / "flow.html").read_text(encoding="utf-8")
    links = '<a href="index.html">波形工作台</a><a href="showcase.html">專案展示</a>'
    for old, new in ((links, f'<a href="{SOURCE}">原始碼</a>'), ('href="showcase.html"', 'href="./"'), ('href="flow.html"', 'href="./"')):
        if page.count(old) != 1:
            raise ValueError(f"flow.html has {page.count(old)} times {old}")
        page = page.replace(old, new)
    (output / "index.html").write_text(page, encoding="utf-8", newline="\n")
    for name in ("flow.js", "flow-worker.js", "style.css"):
        (output / name).write_bytes((dist / name).read_bytes())
    (output / "flow-tools.zip").write_bytes(tools())
    return {path.name: path.stat().st_size for path in sorted(output.iterdir())}


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    cli.add_argument("output", type=Path)
    print(json.dumps(build(cli.parse_args().output), indent=1))
