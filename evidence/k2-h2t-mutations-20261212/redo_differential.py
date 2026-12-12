import gzip, io, sys
sys.path.insert(0, "tests"); sys.path.insert(0, "packages/fault-sim")
import run_h2t_spike as r
with gzip.open("evidence/k2-h2t-spike-20261212T060536Z-be8e11c1/spike.trace.gz", "rt", encoding="ascii") as t:
    events = r.parse(t)
try:
    print("PASS", r.compare(r.program(r.SEED), events)[0])
except ValueError as e:
    print("CAUGHT", str(e)[:110])
