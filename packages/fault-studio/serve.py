"""Serve the local demo with a bounded live FaultDebug waveform check."""
import argparse
from hashlib import sha256
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import subprocess
import sys
from urllib.parse import urlsplit

from refresh_demo import COMPILE, DIST, ROOT, RUNTIME, WAVE, read


class Studio(SimpleHTTPRequestHandler):
    static_routes = {"/", "/index.html", "/showcase.html", "/style.css", "/evidence.js", "/studio.js"}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=DIST, **kwargs)

    def respond(self, value, status=200):
        payload = json.dumps(value, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(payload)

    def local_host(self):
        port = self.server.server_port
        return self.headers.get("Host") in (f"127.0.0.1:{port}", f"localhost:{port}")

    def do_GET(self):
        if not self.local_host():
            self.send_error(403)
            return
        route = urlsplit(self.path).path
        if route == "/api/health":
            self.respond({"service": "faultstudio-local", "waveform_check": True})
        elif route in self.server.receipts:
            self.respond(self.server.receipts[route])
        elif route in self.static_routes:
            super().do_GET()
        else:
            self.send_error(404)

    def do_HEAD(self):
        if not self.local_host():
            self.send_error(403)
        elif urlsplit(self.path).path in self.static_routes:
            super().do_HEAD()
        else:
            self.send_error(404)

    def do_POST(self):
        if not self.local_host():
            self.send_error(403)
            return
        if (self.path != "/api/verify-waveform" or self.headers.get("Content-Length", "0") != "0"
                or self.headers.get("Sec-Fetch-Site", "same-origin") not in ("same-origin", "none")):
            self.send_error(400)
            return
        try:
            if sha256(self.server.vcd.read_bytes()).hexdigest() != self.server.vcd_hash:
                raise ValueError("source VCD differs from the verified archive")
            completed = subprocess.run(self.server.command, capture_output=True, check=True, timeout=12)
            signal = json.loads(completed.stdout)
            if signal != self.server.wave:
                raise ValueError("the new VCD parse differs from the verified snapshot")
            self.respond({"verified": True, "backend": "FaultDebug", "changes": len(signal["changes"])})
        except (OSError, ValueError, subprocess.SubprocessError):
            self.respond({"verified": False}, status=422)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--port", type=int, default=8766)
    args = cli.parse_args()
    wave_dir, audit = read(WAVE)
    rtl_id = audit["actual_rtl"]["run_id"]
    rtl_dir, _ = read(rtl_id)
    committed_wave = json.loads((wave_dir / "actual-rtl.stdout").read_bytes())
    vcd = rtl_dir / "waveform.vcd"
    command = [sys.executable, "-B", str(ROOT / "fv.py"), "debug", "waveform", str(vcd)]
    for name in committed_wave["signal_widths"]:
        command.extend(("--signal", name))
    with ThreadingHTTPServer(("127.0.0.1", args.port), Studio) as server:
        server.wave = committed_wave
        server.vcd = vcd
        server.vcd_hash = audit["actual_rtl"]["waveform_sha256"]
        server.command = command
        server.receipts = {f"/evidence/{run}/receipt.json": read(run)[1] for run in (rtl_id, RUNTIME, COMPILE)}
        print(f"http://127.0.0.1:{server.server_port}/", flush=True)
        server.serve_forever()


if __name__ == "__main__":
    main()
