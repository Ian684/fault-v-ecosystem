"""The v1 job driver with ordinary buffers: the compiler must not reuse what it read before an engine wrote."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
DRIVER = ROOT / "packages/fault-sdk/fault_v_job.h"
APP = """#include "fault_v_job.h"
static _Alignas(4) int16_t source[64], copied[64];

int main(void)
{
    fv_job_observation observed;
    int32_t total = 0;
    for (int32_t round = 1; round <= 3; ++round) {
        for (int i = 0; i < 64; ++i)
            source[i] = (int16_t)(round * 100 + i);
        if (fv_job_submit(FV_JOB_DMA, (uint32_t)source, 0, (uint32_t)copied, 32) != FV_JOB_OK
                || fv_job_wait(FV_JOB_DMA, 512, &observed) != FV_JOB_OK)
            return 2;
        total += copied[1];
    }
    return total;
}
"""


@unittest.skipUnless(shutil.which("riscv64-unknown-elf-gcc"), "needs the RISC-V GCC; the Linux host suite runs it")
class OrdinaryBufferTests(unittest.TestCase):
    def total(self, driver):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            # The SDK adds its own copy of the driver, so a changed one gets another name.
            (folder / "app.c").write_text(APP.replace('#include "fault_v_job.h"', driver))
            for command in (["firmware", "build", "--source", folder / "app.c", "--output-dir", folder / "build"],
                            ["sim", "run", folder / "build/firmware.fvp", "--max-steps", "20000"]):
                done = subprocess.run([sys.executable, "-B", ROOT / "fv.py", *command, "--target", "fv1-asic-core"],
                                      capture_output=True, text=True, timeout=100)
                self.assertEqual(done.returncode, 0, done.stderr)
            return json.loads(done.stdout)["output"]["program_status"]

    def test_results_of_every_round_are_seen(self):
        self.assertEqual(self.total('#include "fault_v_job.h"'), 101 + 201 + 301)

    def test_the_program_notices_a_driver_without_the_barrier(self):
        text = DRIVER.read_text(encoding="utf-8")
        self.assertEqual(text.count('__asm__ volatile("" ::: "memory");'), 1)
        self.assertNotEqual(self.total(text.replace('__asm__ volatile("" ::: "memory");', "")), 101 + 201 + 301)


if __name__ == "__main__":
    unittest.main()
