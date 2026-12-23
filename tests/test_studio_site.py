"""The online demo: what build_site.py packs, and that it runs without the repository and without onnx (tests/run_studio_site.cjs: browser)."""
from io import BytesIO
import json
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest import mock
from zipfile import ZipFile

try:
    import numpy  # noqa: F401  the proof needs it
except ModuleNotFoundError as error:
    raise unittest.SkipTest(f"{error.name} is not installed") from error

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), *(str(ROOT / "packages" / name) for name in ("fault-studio", "fault-cc", "fault-nn", "fault-sim"))]
import build_site  # noqa: E402
import native  # noqa: E402
import stream_v2  # noqa: E402

RECORD = ROOT / "evidence" / build_site.BOARD_RUN
ALONE = """
import json, sys
class Absent:
    def find_spec(self, name, path=None, target=None):
        if name.split(".")[0] in ("onnx", "google"):
            raise ModuleNotFoundError(name)
sys.meta_path.insert(0, Absent())
sys.path.insert(0, sys.argv[1] + "/packages/fault-studio")
import browser_flow
flow = browser_flow.Flow()
runs = [flow.replay(*asked) for asked in json.loads(sys.argv[2])]
inside = [module.__file__ for module in list(sys.modules.values()) if (getattr(module, "__file__", None) or "").startswith(sys.argv[3])]
print(json.dumps([flow.time(), runs, inside]))
"""


class Site(unittest.TestCase):
    def test_the_demo_alone_gives_the_answers_of_the_reference(self):
        asked = [["outer_race", 0.45, 28, 1], ["inner_race", 0.8, 45, 2], ["normal", 0.45, 15, 3]]
        with TemporaryDirectory() as temp:
            ZipFile(BytesIO(build_site.tools())).extractall(temp)
            run = subprocess.run([sys.executable, "-I", "-B", "-c", ALONE, temp, json.dumps(asked), str(ROOT / "packages")],
                                 cwd=temp, capture_output=True, text=True)
        self.assertEqual(run.returncode, 0, run.stderr[-2000:])
        time, runs, inside = json.loads(run.stdout)
        self.assertEqual(inside, [])                       # nothing came from this repository
        report = json.loads((RECORD / "report.json").read_bytes())
        self.assertEqual(time, report["time"])
        ir = native.parse(json.loads((RECORD / "network.json").read_bytes()), report["import"]["onnx_sha256"])
        for replay, (kind, *_) in zip(runs, asked):
            wanted = [best for _, best, *_ in stream_v2.stream(ir, replay["samples"], report["hop"])]
            self.assertEqual([hop["class"] for hop in replay["hops"]], wanted)
            names = [report["classes"][index] for index in replay["truth"]]
            self.assertEqual(names, ["normal"] * 4 + [kind] * 4 + ["normal"] * 4)

    def test_the_same_input_gives_the_same_site(self):
        with TemporaryDirectory() as temp:
            sizes = build_site.build(Path(temp) / "site")
            page = (Path(temp) / "site/index.html").read_text(encoding="utf-8")
            self.assertEqual((Path(temp) / "site/flow-tools.zip").read_bytes(), build_site.tools())
            files = set(re.findall(r'(?:src|href)="([^":#]+)"', page)) - {"./"}
            self.assertLessEqual(files | {"flow-worker.js", "flow-tools.zip"}, set(sizes))
            with self.assertRaises(FileExistsError):
                build_site.build(Path(temp) / "site")

    def test_a_changed_image_or_record_is_refused(self):
        read = Path.read_bytes
        for name in ("receipt.json", "load.hex", "network.json"):
            with mock.patch.object(Path, "read_bytes", lambda path, name=name: read(path) + b" " * (path.name == name)), \
                    self.assertRaisesRegex(ValueError, "board receipt"):
                build_site.tools()

    def test_what_the_page_says_about_the_board(self):
        boots = [event for event in map(json.loads, (RECORD / "board.jsonl").read_text().splitlines()) if event["event"] == "boot"]
        report = json.loads((RECORD / "report.json").read_bytes())
        answers = {len(boot["entries"]) / (len(report["classes"]) + 2) for boot in boots}
        text = (ROOT / "packages/fault-studio/dist/flow.js").read_text(encoding="utf-8")
        self.assertIn(build_site.BOARD_RUN, text)
        self.assertEqual((len(boots), answers), (2, {60.0}))
        self.assertIn("兩次開機，每次 60 個答案", text)


if __name__ == "__main__":
    unittest.main()
