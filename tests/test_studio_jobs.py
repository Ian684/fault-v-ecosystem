"""FaultStudio build jobs: every way a step can end reaches the job record, and a cancelled step ends the job as cancelled."""
from functools import partial
from pathlib import Path
import sys
from threading import Event, Timer
from time import monotonic, sleep
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "packages/fault-studio"))
import compiler  # noqa: E402

SLEEP = [sys.executable, "-c", "import time; time.sleep(60)"]


def python(code):
    return [sys.executable, "-c", code]


class JobTests(unittest.TestCase):
    def unfinished(self, run, *args, **options):
        with self.assertRaises(compiler.Unfinished) as stop:
            run(*args, **options)
        return stop.exception.fields

    def finish(self, jobs, job):
        deadline = monotonic() + 20
        while jobs.get(job)["status"] == "running" and monotonic() < deadline:
            sleep(0.02)
        return jobs.get(job)

    def test_every_way_a_step_can_end(self):
        run = partial(compiler.run_step, "Step", timeout=20, cancelled=Event())
        self.assertEqual(run(python("print('ok')")).strip(), b"ok")
        fails = python("import sys; print('FAIL'); sys.exit('第 3 行有錯')")
        self.assertEqual(self.unfinished(run, fails), {"status": "failed", "error": "Step failed", "compiler_exit": 1,
                                                       "detail": "第 3 行有錯"})
        self.assertEqual(run(fails, verdict=True).strip(), b"FAIL")
        self.assertEqual(self.unfinished(run, python("import sys; sys.exit(1)"), verdict=True)["status"], "failed")
        late = self.unfinished(run, SLEEP, timeout=0.3)
        self.assertEqual((late["status"], late["error"]), ("timed_out", "Step exceeded the configured time limit"))
        self.assertNotEqual(late["compiler_exit"], 0)
        cancelled = Event()
        Timer(0.3, cancelled.set).start()
        self.assertEqual(self.unfinished(run, SLEEP, cancelled=cancelled)["status"], "cancelled")
        self.assertEqual(self.unfinished(run, SLEEP, cancelled=cancelled)["compiler_exit"], None)

    def test_cancel_in_the_board_bundle_steps_ends_the_job_as_cancelled(self):
        jobs, real, started = compiler.BuildJobs(sys.executable, 30), compiler.run_step, Event()

        def slow(step, command, *args, **options):
            started.set()
            return real(step, SLEEP, *args, **options)

        with mock.patch.object(compiler, "run_step", slow), mock.patch.object(
                jobs, "build_v2_network", lambda job, execute: jobs.v2_board_bundle("pu3_gap", None, execute)):
            job = jobs.start(compiler.V2_NETWORK_JOB)["id"]
            self.assertIsNone(jobs.start("speech"))
            started.wait(20)
            self.assertTrue(jobs.cancel(job))
            record = self.finish(jobs, job)
        self.assertEqual((record["status"], record["error"]), ("cancelled", "2.0 input stream cancelled"))
        self.assertFalse(jobs.cancel(job))

    def test_reason_of_a_failure_is_kept(self):
        jobs = compiler.BuildJobs("no-such-python", 5)
        record = self.finish(jobs, jobs.start("speech")["id"])
        self.assertEqual(record["status"], "failed")
        self.assertIn("FileNotFoundError", record["detail"])


if __name__ == "__main__":
    unittest.main()
