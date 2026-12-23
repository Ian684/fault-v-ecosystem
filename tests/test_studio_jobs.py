"""FaultStudio build jobs: every way a step can end reaches the job record, a cancelled step ends the job as cancelled, and a
result that differs from the RTL record or is not proven is refused."""
from functools import partial
import json
from pathlib import Path
import sys
from threading import Event, Timer
from time import monotonic, sleep
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "packages/fault-studio"))
import compiler  # noqa: E402
import serve  # noqa: E402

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
        for no_verdict in ("sys.exit(1)", "print('usage'); sys.exit(2)"):
            self.assertEqual(self.unfinished(run, python(f"import sys; {no_verdict}"), verdict=True)["status"], "failed")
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

    def test_engine_job_needs_the_answer_and_cycles_of_the_rtl(self):
        jobs = compiler.BuildJobs(sys.executable, 30)
        for name, backend, cpu_cycles, cycles in (("kws10_primary_flat", "packed", 130_766_632, 8_118_907),
                                                  ("pu3_gap", "scalar", 72_561_202, 1_102_539)):
            rtl = compiler.engine_cycles(name)[0]
            seen = {"package_sha256": rtl["package_sha256"], "logits": rtl["logits"], "class": "x", "network_cycles": 2,
                    "timing": {"gpio_1_to_2_cycles": [cycles]}, "lab_input_cycles": 1, "cycles_by_function": {"f": 3}}
            result, stdout = jobs.time_engine(name, Path("work"), lambda *_: json.dumps(seen))
            self.assertEqual((result["cycles"], result["cpu_backend"], result["cpu_cycles"], result["rtl_boots"], json.loads(stdout)),
                             (cycles, backend, cpu_cycles, 2, seen))
            for change in ({"package_sha256": "0" * 64}, {"logits": [0, *rtl["logits"][1:]]},
                           {"timing": {"gpio_1_to_2_cycles": [cycles + 1]}}):
                with self.assertRaisesRegex(ValueError, "does not run as it did on the RTL"):
                    jobs.time_engine(name, Path("work"), lambda *_: json.dumps({**seen, **change}))

    def test_network_job_needs_a_proof_of_the_image_it_built(self):
        jobs = compiler.BuildJobs(sys.executable, 30)
        proof = {"result": "PROVEN", "load_sha256": "a", "hops": 35, "samples": 2240, "claim": "every stream", "terms": 9}
        seen, _ = jobs.v2_proof("image", "graph", "a", lambda *_, **options: json.dumps(proof) if options == {"verdict": True} else "")
        self.assertEqual(seen, {"result": "PROVEN", "hops": 35, "samples": 2240, "claim": "every stream"})
        for change, reason in (({"result": "DIFFERS"}, "DIFFERS"), ({"load_sha256": "b"}, "PROVEN"),
                               ({"result": "NOT_PROVEN", "reason": "a branch on an input"}, "a branch on an input")):
            with self.assertRaisesRegex(ValueError, f"not proven: {reason}"):
                jobs.v2_proof("image", "graph", "a", lambda *_, **options: json.dumps({**proof, **change}))

    def test_report_of_each_locked_v2_target(self):
        for target, cases, own_runs in (("fv2-pynq-k4_75", 17, ["os_seq"]),
                                        ("fv2-pynq-h2t-k4_62", 20, ["os_seq", "int04_interleaved", "int04_solo", "o02"])):
            report = serve.v2_report(target)
            self.assertEqual((report["target"], report["board"]["passed"], report["board"]["total"]), (target, cases, cases))
            self.assertEqual(list(report["os"]["cases"].items()), [
                (name, "PASS") for name in ("round_robin", "priority_aging", "directed_negative", *own_runs)])
            shown = {"sdk", *(case["case"] for case in report["nn"]["cases"]), *report["os"]["cases"]}
            self.assertEqual(shown, set(report["board"]["cases"]))
        entry, receipts = serve.v2_activation(target)
        run, digest, board = receipts["board"]
        # A program whose RTL run is not one of the lock is shown without an RTL verdict.
        other = {**board, "cases": {**board["cases"], "o02": {**board["cases"]["o02"], "rtl_receipt": "another-run"}}}
        with mock.patch.object(serve, "v2_activation", lambda _: (entry, {**receipts, "board": (run, digest, other)})):
            self.assertEqual(serve.v2_report(target)["os"]["cases"]["o02"], "—")

    def test_reason_of_a_failure_is_kept(self):
        jobs = compiler.BuildJobs("no-such-python", 5)
        record = self.finish(jobs, jobs.start("speech")["id"])
        self.assertEqual(record["status"], "failed")
        self.assertIn("FileNotFoundError", record["detail"])


if __name__ == "__main__":
    unittest.main()
