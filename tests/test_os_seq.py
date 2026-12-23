"""Exercise the production sequencer init against a write recorder, without RTL."""
import importlib.util
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
OS = ROOT / "packages/fault-os"
# Sparse worktrees can point at the original read-only archive.
ARCHIVE = Path(os.environ.get("FV_EVIDENCE", ROOT / "evidence")) / "k7-v2-nn-20261223T094515Z-ba8ad617"


class SequencerInit(unittest.TestCase):
    @unittest.skipUnless(shutil.which("gcc"), "host gcc required")
    @unittest.skipUnless(importlib.util.find_spec("numpy"), "fv2c needs numpy; numpy is not installed in this interpreter; the Linux host suite runs it")
    def test_write_trace_and_rejections(self):
        with tempfile.TemporaryDirectory() as work:
            subprocess.run([sys.executable, "-B", ROOT / "packages/fault-cc/v2_bound/fv2c.py",
                            ARCHIVE / "pu3_flat/model.json", work, "--hop=64", "--fw-bytes=4096"],
                           check=True, capture_output=True)
            for name in ("pu3_flat", "pu3_gap", "kws10_primary_flat", "kws10_gap", "OS03"):
                with self.subTest(model=name):
                    # One file per model: Windows can keep an executable that just ran locked, so relinking the same
                    # name fails now and then with "Permission denied".
                    exe = Path(work) / f"os_seq_host_{name}.exe"
                    options = ["-DFV_OS_SEQ_FW_BYTES=4096", "-I", work] if name == "OS03" else ["-I", ARCHIVE / name]
                    subprocess.run(["gcc", "-std=c11", "-Wall", "-Werror", "-O2", *options,
                                    "-I", OS, ROOT / "tests/os_seq_host.c", OS / "fault_os.c",
                                    "-o", exe], check=True)
                    subprocess.run([exe], check=True)
