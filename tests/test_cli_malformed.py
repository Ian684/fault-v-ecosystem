"""A damaged input file ends a command with exit 1 and one line on stderr: no traceback, no silence, no value cut to fit."""
import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import fv

APP = fv.ROOT / "evidence/k8-scenario-a-v1-20261204T121247Z-724fc8bf/app"
BENCH = fv.ROOT / "evidence/k5-bench-validation-20261207T044014Z-93778959/priority_aging.json"
V1, V2 = ["--target", "fv1-asic-core"], ["--target", "fv2-pynq-k4_75"]
UNUSABLE = {"deep nesting": b"[" * 100000, "null": b"null", "list": b"[]", "number": b"7", "text": b'"x"',
            "empty object": b"{}", "empty file": b"", "not UTF-8": b"\xff\xfe", "huge number": b"9" * 5000,
            "duplicate key": b'{"a": 1, "a": 2}'}
# lui x5, 0x20002; lw x6, 0(x5); sw x6, 8(x5); ebreak: copy one input word to the output.
COPY = (0x200022B7, 0x0002A303, 0x0062A423, 0x00100073)


def call(*argv):
    out, err = io.StringIO(), io.StringIO()
    with mock.patch.object(sys, "argv", ["fv.py", *map(str, argv)]), mock.patch.object(sys, "path", list(sys.path)), \
            contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            code = fv.main()
        except SystemExit as stop:
            code = stop.code
    return code, out.getvalue(), err.getvalue()


class MalformedInputTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.dir = Path(temp.name)
        self.image = self.dir / "image"
        self.image.mkdir()
        entry = next(item for item in fv.read_json((fv.CONTRACTS / "target.lock.json").read_bytes())["v2_targets"]
                     if item["id"] == V2[1])
        self.identity = {"target": entry["id"], "contract_sha256": entry["contract_sha256"]}
        self.write_image({**self.identity, "entry": 0, "dmem_base": 0x10000000})
        (self.image / "load.hex").write_text("".join(f"{4 * i:08x} {word:08x}\n" for i, word in enumerate(COPY)))

    def write_image(self, image):
        (self.image / "image.json").write_text(json.dumps(image))

    def refused(self, *argv):
        code, out, err = call(*argv)
        self.assertEqual((code, out), (1, ""), err)
        self.assertRegex(err, r"\A[^\n]+\n\Z")
        return err

    def test_unusable_json_in_every_command(self):
        bad = self.dir / "bad.json"
        bundle = self.dir / "bundle"
        self.assertEqual(call("v2", "board-prepare", self.image, "--mode", "halt", "--results", 1,
                              "--output-dir", bundle, *V2)[0], 0)
        commands = {
            "firmware inspect": ("firmware", "inspect", bad, *V1),
            "sim run": ("sim", "run", bad, *V1),
            "sim replay": ("sim", "replay", APP / "firmware.fvp", "--trace", bad, *V1),
            "debug diff": ("debug", "diff", bad, bad),
            "debug profile": ("debug", "profile", bad),
            "debug script": ("debug", "script", APP / "firmware.fvp", bad, *V1,
                             "--symbols", APP / "firmware-symbols.stdout", "--listing", APP / "disassembly.stdout"),
            "os status": ("os", "status", bad),
            "os build": ("os", "build", *V1, "--models", bad, "--output-dir", self.dir / "os"),
            "lab bench": ("lab", "bench", bad, BENCH),
            "lab sweep": ("lab", "sweep", "--manifest", bad),
            "v2 sim": ("v2", "sim", self.image, *V2),
            "v2 board-prepare": ("v2", "board-prepare", self.image, "--mode", "halt", "--results", 1,
                                 "--output-dir", self.dir / "unused", *V2),
            "v2 board-ingest bundle": ("v2", "board-ingest", bundle, BENCH, "--expected", self.image / "none", *V2),
        }
        (self.image / "none").write_text("")
        for kind, raw in UNUSABLE.items():
            for path in (bad, self.image / "image.json", bundle / "manifest.json"):
                path.write_bytes(raw)
            for name, argv in commands.items():
                with self.subTest(command=name, document=kind):
                    self.refused(*argv)

    def test_words_over_32_bits_are_refused(self):
        words = self.dir / "words.hex"
        words.write_text("0000002a\n")
        code, out, err = call("v2", "sim", self.image, "--input", words, *V2)
        self.assertEqual((code, json.loads(out)["output"]), (0, ["0000002a"]), err)
        for text in ("1ffffffff\n", "-1\n"):
            words.write_text(text)
            with self.subTest(word=text.strip()):
                self.assertIn("at most 32 bits", self.refused("v2", "sim", self.image, "--input", words, *V2))
                bundle = self.dir / "bundle"
                self.assertIn("at most 32 bits", self.refused("v2", "board-prepare", self.image, "--input", words,
                              "--mode", "halt", "--results", 1, "--output-dir", bundle, *V2))
                self.assertFalse(bundle.exists())

    def test_board_record_with_impossible_words(self):
        bundle, expected, record = (self.dir / name for name in ("bundle", "expected.hex", "board.jsonl"))
        expected.write_text("")
        call("v2", "board-prepare", self.image, "--mode", "halt", "--results", 1, "--output-dir", bundle, *V2)
        for word in ("x", 1 << 40, -1, None):
            record.write_text(json.dumps({"event": "boot", "boot": 0, "entries": [[0, word]], "status": 0}) + "\n")
            with self.subTest(word=word):
                self.refused("v2", "board-ingest", bundle, record, "--expected", expected, *V2)

    def test_messages_say_what_is_wrong(self):
        self.write_image({"target": V2[1], "entry": 0})
        self.assertIn("'contract_sha256'", self.refused("v2", "sim", self.image, *V2))
        self.write_image(self.identity)                                    # no entry: an image from v2 compile
        self.assertIn("needs firmware from v2 build", self.refused("v2", "debug", self.image, self.image / "none", *V2))

    def test_an_output_folder_may_be_nested_but_not_reused(self):
        sys.path[:0] = [str(fv.ROOT / "packages" / name) for name in ("fault-sdk", "fault-os")]
        import build_local
        import build_soc
        main = fv.ROOT / "examples/soc-dma/main.c"
        models = fv.ROOT / "evidence/k4-os-model-fit-20261204T100125Z-30784f6b/receipt.json"
        out = self.dir / "new"
        board = ("board", "prepare", "--firmware", APP / "firmware.fvp", *V1, "--bundle", out / "board/bundle")
        self.assertEqual(call(*board)[0], 0)
        self.assertIn("already exists", self.refused(*board))
        stop = ValueError("no compiler in this test")
        with mock.patch.object(build_local, "build", side_effect=stop), mock.patch.object(build_soc, "build", side_effect=stop):
            for name, *command in (("sdk", "firmware", "build", "--source", main), ("os", "os", "build", "--models", models)):
                command += ["--output-dir", out / name / "build", *V1]
                with self.subTest(command=name):
                    self.assertIn("no compiler in this test", self.refused(*command))
                    self.assertTrue((out / name / "build").is_dir())
                    self.assertIn("already exists", self.refused(*command))

    def test_contract_inspect_covers_every_target(self):
        for target in ("fv1-asic-core", "fv1-fpga-demo", "fv2-pynq-k4_75", "fv2-pynq-h2t-k4_62"):
            code, out, err = call("contract", "inspect", "--target", target)
            self.assertEqual((code, json.loads(out)["id"]), (0, target), err)
        self.assertIn("UNSUPPORTED_TARGET", self.refused("contract", "inspect", "--target", "fv3"))


if __name__ == "__main__":
    unittest.main()
