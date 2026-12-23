"""FaultStudio's page flow.html: what the service accepts, and which image it sends to the board."""
from base64 import b64encode
import io
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "packages/fault-studio"))
import compiler  # noqa: E402
import serve  # noqa: E402

EXAMPLE = ROOT / "examples/bearing-alarm"


class Requests(unittest.TestCase):
    own = {"model": b64encode(b"net").decode(), "data": b64encode(b"windows").decode(), "suffix": ".npy", "sample_rate": 100, "hop": None}

    def test_good_requests(self):
        source = compiler.flow_request(json.dumps({**self.own, "classes": "\u6b63\u5e38,\u7570\u5e38"}))
        self.assertEqual((source["model"], source["data"], source["classes"]), (b"net", b"windows", "\u6b63\u5e38,\u7570\u5e38"))
        source = compiler.flow_request('{"example": true, "sample_rate": 48000}')
        self.assertEqual((source["model"], source["sample_rate"]), ((EXAMPLE / "network.onnx").read_bytes(), 48000))

    def test_bad_requests(self):
        for change in ({"suffix": "/../x.npy"}, {"suffix": None}, {"model": "*"}, {"sample_rate": 0}, {"sample_rate": "16000"},
                       {"sample_rate": True}, {"sample_rate": float("nan")}, {"sample_rate": 1e300}, {"hop": 0}, {"hop": 1.5}, {"hop": 1 << 30},
                       {"classes": ["a"]}, {"classes": "a\nb"}, {"classes": "a" * 1001}):
            with self.subTest(change), self.assertRaises((ValueError, KeyError, TypeError)):
                compiler.flow_request(json.dumps({**self.own, **change}))
        for body in ("[]", "1", "{", "{}"):
            with self.subTest(body), self.assertRaises((ValueError, KeyError, TypeError)):
                compiler.flow_request(body)

    def service(self, jobs, board=True, body=b""):
        """(status, answer) of start_flow without a socket."""
        seen = []
        handler = SimpleNamespace(server=SimpleNamespace(board=board, builds=jobs), headers={"Content-Length": str(len(body))},
                                  connection=mock.Mock(), rfile=io.BytesIO(body), respond=lambda value, status=200: seen.append((status, value)))
        return handler, seen

    def test_only_a_checked_image_goes_to_the_board(self):
        good = {"id": "a", "status": "passed", "verification_scope": "V2_OWN_NETWORK", "report": {"replay": {}}}
        for record, board, status in ((good, True, 202), (good, False, 422), (None, True, 422), ({**good, "status": "running"}, True, 422),
                                      ({**good, "verification_scope": "V2_COMPILE"}, True, 422), ({**good, "report": {}}, True, 422)):
            jobs = mock.Mock(get=mock.Mock(return_value=record), start=mock.Mock(return_value={"id": "b"}))
            handler, seen = self.service(jobs, board)
            serve.Studio.start_flow(handler, "a")
            self.assertEqual(seen[0][0], status)
            self.assertEqual(jobs.start.called, status == 202)

    def test_a_request_starts_one_job(self):
        jobs = mock.Mock(start=mock.Mock(return_value=None))
        handler, seen = self.service(jobs, body=b'{"example": true}')
        serve.Studio.start_flow(handler, None)
        self.assertEqual((seen[0][0], jobs.start.call_args[0][0]), (409, compiler.FLOW_JOB))
        handler, seen = self.service(jobs, body=b'{"example": 1}')
        serve.Studio.start_flow(handler, None)
        self.assertEqual(seen[0][0], 422)

    def test_the_step_that_failed_is_named(self):
        jobs = compiler.BuildJobs("python", 5)

        def execute(step, command, **_):
            self.assertIn("--hop=64", command)
            raise compiler.Unfinished(status="failed", error=f"{step} failed", detail="step: import\r\nstep: compile\r\nREJECTED: hop")
        with TemporaryDirectory() as temp, mock.patch.object(compiler, "ROOT", Path(temp)), self.assertRaises(compiler.Unfinished) as stop:
            (Path(temp) / ".tooling").mkdir()
            jobs.build_flow("a", compiler.flow_request(json.dumps({**self.own, "hop": 64})), execute)
        self.assertEqual((stop.exception.fields["step"], stop.exception.fields["detail"]), ("compile", "REJECTED: hop"))

    def test_a_changed_image_does_not_go_to_the_board(self):
        with TemporaryDirectory() as temp, mock.patch.object(compiler, "ROOT", Path(temp)):
            (Path(temp) / "out").mkdir()
            (Path(temp) / "out/load.hex").write_bytes(b"other")
            with self.assertRaisesRegex(ValueError, "digest mismatch"):
                compiler.BuildJobs("python", 5).run_flow_board({"id": "a", "folder": "out", "artifacts": {"load.hex": "0" * 64}}, None)


if __name__ == "__main__":
    unittest.main()
