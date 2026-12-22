"""The fast 1.0 kernels on the host: equal to the portable ones, and the check notices each planted fault."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
HOST, NN = ROOT / "tests/host_v1", ROOT / "packages/fault-nn"
VECTORS = ROOT / "evidence/v1-custom-20261203T092031Z-37bb55f1/fv1-asic-core/vectors.txt"
# The sanitizers also see reads outside an operand, misaligned words and signed overflow. TDM-GCC on Windows lacks them.
SANITIZE = [] if sys.platform == "win32" else ["-fsanitize=address,undefined", "-fno-sanitize-recover=all"]
FAULTS = {
    "half of a skewed word is lost": ("held | next << 8 * lead", "held"),
    "the lanes behind the last word are lost": ("for (size_t i = 4 * words; i < lanes;", "for (size_t i = 4 * words; i + 4 <= lanes;"),
    "one word of four is counted twice": ("sum = fv_isa_dot4acc(sum, x[3], y[3]);", "sum = fv_isa_dot4acc(sum, x[2], y[2]);"),
    "a refused job counts as done": ("!= JOB_DONE)", "& JOB_BUSY)"),
    "the sum is read while the job runs": ("if (!completed(engine))", "if (!REG32(engine + JOB_STATUS))"),
    "each filter gets the weights before its own": ("            row += lanes;\n", ""),
    "the filters after a refusal get the first weights": ("layer->weights + fv_isa_mul16(", "layer->weights + 0 * fv_isa_mul16("),
    "the lower bound is not applied": ("if (value < lower) {", "if (value < lower - 256) {"),
    "the bias wraps": ("(uint32_t)fv_isa_addsat((uint32_t)sum, (uint32_t)bias)", "(uint32_t)sum + (uint32_t)bias"),
    "a job may have more than 1024 words": ("lanes <= 4096 &&", "lanes <= 40960 &&"),
    "a running job of somebody else is overwritten": (" && !(REG32(engine + JOB_STATUS) & JOB_BUSY)", ""),
    "an output may touch the bias": ("layer->filters * sizeof(*layer->bias)", "layer->filters"),
}


@unittest.skipUnless(shutil.which("gcc"), "host gcc required")
class HostKernels(unittest.TestCase):
    def test_equal_to_the_portable_kernels_and_faults_are_noticed(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
            def gcc(*words):
                subprocess.run(["gcc", "-std=c11", "-O1", *SANITIZE, "-I", HOST, "-I", NN, *words], cwd=folder, check=True)

            def check(name):
                gcc("check_kernels.o", "engine.o", "fault_nn.o", f"{name}.o", "-o", f"{name}.exe")
                return subprocess.run([Path(folder) / f"{name}.exe", VECTORS], capture_output=True, text=True, timeout=60)

            def planted(item):
                index, (old, new) = item
                source = Path(folder) / f"fault{index}.c"
                source.write_text(text.replace(old, new), encoding="ascii")
                gcc("-w", "-c", source.name)
                return check(source.stem).returncode
            text = (NN / "fault_nn_v1.c").read_text(encoding="ascii")
            for old, _ in FAULTS.values():
                self.assertEqual(text.count(old), 1, old)
            gcc("-Wall", "-Wextra", "-Werror", "-c", HOST / "check_kernels.c", HOST / "engine.c", NN / "fault_nn.c",
                NN / "fault_nn_v1.c")
            done = check("fault_nn_v1")
            self.assertEqual((done.returncode, done.stdout[-6:].strip()), (0, "equal"), done.stdout + done.stderr[-2000:])
            with ThreadPoolExecutor(3) as pool:
                for label, code in zip(FAULTS, pool.map(planted, enumerate(FAULTS.values()))):
                    with self.subTest(fault=label):
                        self.assertNotEqual(code, 0)


if __name__ == "__main__":
    unittest.main()
