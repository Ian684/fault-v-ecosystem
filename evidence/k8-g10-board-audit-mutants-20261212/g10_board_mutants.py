"""Mutation checks for tests/audit_g10_board.py: each mutant must be rejected or change the result."""
import copy, json, sys
from pathlib import Path
import numpy as np
sys.path.insert(0, "E:/Codex/fault-v-ecosystem/tests")
import audit_g10_board as A
from run_rtl import hardware_blob
HW = Path("E:/Codex/Fault_V2_Diamond/fault-v"); DATA = Path("E:/Codex/Fault_V2_Diamond/data")
model = json.loads(hardware_blob(HW, A.PIN, A.MODEL))
bundles = DATA / "derived/board/bundles_g10"
job = json.loads((bundles / "B10_K4_50_primary/job.json").read_bytes())
stream = np.fromfile(bundles / "B10_K4_50_primary/stream.bin", dtype=np.int8).astype(np.int64)
oj = {"hop": 256, "segments": [[s * 4 // 256, nh] for _, s, c, nh in job["segments"]]}
comp = A.independently_compute(model, stream, oj)
ref = {u: comp[s * 4 // 256] for u, s, _, _ in job["segments"]}
def load(cfg):
    return (json.loads(hardware_blob(HW, A.PIN, A.RUN + f"{cfg}/manifest.json")),
            hardware_blob(HW, A.PIN, A.RUN + f"{cfg}/receipts.jsonl").decode().splitlines())
base = {cfg: load(cfg) for cfg in ("B10", "B6")}
good, _, _ = A.audit_config("B10", base["B10"][1], base["B10"][0], bundles / "B10_K4_50_primary", ref)
def mutate(cfg, index, fn):
    lines = list(base[cfg][1]); e = json.loads(lines[index]); fn(e); lines[index] = json.dumps(e); return lines
hop5 = 2 + 5  # sixth hop of unit 0
segend0 = 2 + 256
cases = {
  "logit word +1": ("B10", mutate("B10", hop5, lambda e: e["words"].__setitem__(4, (e["words"][4] + 1) & A.MASK))),
  "class word changed": ("B10", mutate("B10", hop5, lambda e: e["words"].__setitem__(12, (e["words"][12] + 1) % 10))),
  "F4 marker wrong hop": ("B10", mutate("B10", hop5, lambda e: e["words"].__setitem__(13, 0xF4000000 | 9))),
  "hop index skipped": ("B10", mutate("B10", hop5, lambda e: e.__setitem__("hop_index", 6))),
  "timestamps out of order": ("B10", mutate("B10", hop5, lambda e: e["ts"].__setitem__(5, e["ts"][4] - 1))),
  "hw CRC changed": ("B10", mutate("B10", segend0, lambda e: e.__setitem__("hw_crc", "00000000"))),
  "drained count off": ("B10", mutate("B10", segend0, lambda e: e.__setitem__("drained_words", e["drained_words"] - 1))),
  "boot failed": ("B10", mutate("B10", segend0, lambda e: e.__setitem__("boot_ok", False))),
  "MMIO check failed": ("B10", mutate("B10", 1, lambda e: e.__setitem__("ok", False))),
  "wrong bit in begin": ("B10", mutate("B10", 0, lambda e: e["sha256"].__setitem__("fv2.bit", "0" * 64))),
  "B6 terminal wrong": ("B6", mutate("B6", segend0, lambda e: e["terminal"].__setitem__("word", 0xF3000000))),
  "segment dropped": ("B10", base["B10"][1][:2] + base["B10"][1][2 + 257:]),
}
results = []
for name, (cfg, lines) in cases.items():
    try:
        A.audit_config(cfg, lines, base[cfg][0], bundles / f"{cfg}_K4_50_primary", ref); results.append((name, "SURVIVED"))
    except (ValueError, KeyError, IndexError) as exc:
        results.append((name, f"caught: {exc}"))
# L2 timing mutant: class-word stamp +6 cycles (order preserved) must change L2 vs SIM
lines = mutate("B10", hop5, lambda e: e["ts"].__setitem__(12, e["ts"][12] + 6))
l2, _, _ = A.audit_config("B10", lines, base["B10"][0], bundles / "B10_K4_50_primary", ref)
results.append(("class stamp +6 cycles", "caught: L2 differs from SIM" if l2 != good else "SURVIVED"))
# oracle mutant: rounding without the half bias
orig = A.independently_compute.__globals__["affine_relu"]
def bad(acc, layer):
    s = acc * layer["M"]; m = np.abs(s) >> layer["shift"]; return np.minimum(np.where(s < 0, 0, m), 127)
A.independently_compute.__globals__["affine_relu"] = bad
comp2 = A.independently_compute(model, stream, oj); A.independently_compute.__globals__["affine_relu"] = orig
ref2 = {u: comp2[s * 4 // 256] for u, s, _, _ in job["segments"]}
try:
    A.audit_config("B10", base["B10"][1], base["B10"][0], bundles / "B10_K4_50_primary", ref2); results.append(("oracle rounding", "SURVIVED"))
except ValueError as exc:
    results.append(("oracle rounding", f"caught: {exc}"))
# bootstrap seed mutant
import statistics
l7, _, _ = A.audit_config("B7", load("B7")[1], load("B7")[0], bundles / "B7_K4_50_primary", ref)
ratios = [statistics.median(l7[u][3:]) / statistics.median(good[u][3:]) for u in sorted(good)]
claimed = json.loads(hardware_blob(HW, A.PIN, A.RUN + "pair_B7_B10.json"))["ci95"]
A.SEED += 1; shifted = A.bootstrap(ratios); A.SEED -= 1
results.append(("bootstrap seed+1", "caught: CI differs from hardware" if shifted != claimed else "SURVIVED"))
results.append(("bootstrap seed unchanged (control)", "matches hardware" if A.bootstrap(ratios) == claimed else "MISMATCH"))
for r in results: print(f"{r[0]}: {r[1]}")
print("survivors:", sum(r[1] == "SURVIVED" for r in results), "of", len(results))
