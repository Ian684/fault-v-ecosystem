# Fault-V Ecosystem

Phase 0 local development repository for FaultSim, FaultSDK, FaultNN, FaultCC, FaultOS, FaultDebug, FaultLab and FaultStudio. The v1 snapshots are derived from hardware Git objects at the frozen commit. Inspect current acceptance and validation limits in STATUS.md and docs/acceptance/ACCEPTANCE.csv.

Run from the repository root with Python 3.11 or later.

```powershell
python fv.py doctor --json
python fv.py contract inspect --target fv1-asic-core
python fv.py contract verify --hardware ../Fault_V2_Diamond/fault-v
python -m unittest discover -s tests -v
python tests/run_rtl.py --hardware ../Fault_V2_Diamond/fault-v --vivado D:/Xilinx/Vivado/2022.2/bin
```

The CPU differential uses the deployed project's pinned CPU RTL and a testbench instruction-memory interface. The run compares every observed commit and the termination record against a hand-calculated golden and the independent Python subset. Evidence is saved by run ID. The test scope is CPU RTL simulation.
