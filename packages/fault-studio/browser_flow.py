"""The bearing alarm in the browser: flow-worker.js runs this file in Pyodide when flow.html has no local service.

A vibration made from the reader's choices goes through the image that ran on the PYNQ-Z2 (tests/run_flow_board.py), on the clock
of FaultSim. The longest time and the proof are computed here as well. build_site.py packs what this file needs.
"""
import json
import math
from pathlib import Path
import random
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), *(str(ROOT / "packages" / name) for name in ("fault-cc", "fault-sim", "fault-nn"))]
RATE, WINDOW, SEGMENT = 16000, 1024, 4                     # of examples/bearing-alarm/train.py; windows between two changes
PASSES = {"outer_race": 3.58, "inner_race": 5.42}


def read(name):
    return json.loads((ROOT / "data" / name).read_bytes())


def vibration(kind, samples, rng, strength, turns):
    """One recording in g, as in train.py; there the strength is 0.25 to 0.6 and the shaft makes 24 to 31 turns per second."""
    waves = [(rng.uniform(0.02, 0.1), order * turns, rng.random()) for order in (1, 2, 3)]
    spread = rng.uniform(0.03, 0.08)
    noise = [rng.gauss(0, spread) for _ in range(samples)]
    signal = [sum(size * math.sin(2 * math.pi * (speed * i / RATE + start)) for size, speed, start in waves) + noise[i] + 0.5 * noise[i - 1]
              for i in range(samples)]
    if kind != "normal":
        fade, tone, period = rng.uniform(700, 1100), rng.uniform(2700, 3500), 1 / (turns * PASSES[kind])
        ring = [math.exp(-i / RATE * fade) * math.sin(2 * math.pi * tone * i / RATE) for i in range(160)]
        at = rng.random() * period
        while at < samples / RATE:
            size = strength * rng.uniform(0.8, 1.2)
            if kind == "inner_race":                       # the damage turns with the shaft, in and out of the load
                size *= 0.35 + 0.65 * (0.5 + 0.5 * math.cos(2 * math.pi * turns * at)) ** 2 * 1.4
            first = int(at * RATE)
            for i, value in enumerate(ring[:samples - first]):
                signal[first + i] += size * value
            at += rng.gauss(1, 0.01) * period
    return signal


class Flow:
    def __init__(self):
        import native
        self.report, self.manifest, self.image = read("report.json"), read("manifest.json"), read("image.json")
        self.ir = native.parse(read("network.json"), self.report["import"]["onnx_sha256"])
        self.loads = [tuple(int(part, 16) for part in line.split()) for line in (ROOT / "data/load.hex").read_text().splitlines()]

    def time(self):
        import time_v2
        return time_v2.report(self.ir, self.image, self.loads, self.manifest, RATE)

    def proof(self):
        import prove_v2
        return prove_v2.prove(self.ir, self.image, self.loads, self.manifest)[0]

    def replay(self, kind, strength, turns, seed):
        """Normal, the chosen state, normal: the samples, and the answers of the image."""
        import check_v2
        rng, names, scale = random.Random(seed), self.report["classes"], self.report["import"]["input"]["scale"]
        states = ["normal", kind, "normal"]
        values = [value for state in states for value in vibration(state, SEGMENT * WINDOW, rng, strength, turns)]
        samples = [max(-128, min(127, round(value / scale))) for value in values]
        _, _, hops, _ = check_v2.replay(self.ir, self.image, self.loads, self.manifest, samples)
        truth = [names.index(state) for state in states for _ in range(SEGMENT)]
        ends = [hops[(i + 1) * WINDOW // self.image["hop"] - 1]["class"] for i in range(len(truth))]
        return {"windows": list(range(len(truth))), "truth": truth, "samples": samples, "hops": hops,
                "correct": sum(a == b for a, b in zip(ends, truth))}
