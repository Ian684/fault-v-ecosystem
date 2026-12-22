# Fault-V Ecosystem

Local development repository for FaultSim, FaultSDK, FaultNN, FaultCC, FaultOS, FaultDebug, FaultLab and FaultStudio. The v1 snapshots are derived from hardware Git objects at the frozen commit. Inspect current acceptance and validation limits in STATUS.md and docs/acceptance/ACCEPTANCE.csv.

Run from the repository root with Python 3.11 or later.

```powershell
python fv.py doctor --json
python fv.py contract inspect --target fv1-asic-core
python fv.py contract verify --hardware ../Fault_V2_Diamond/fault-v
python -m unittest discover -s tests -v
python tests/run_rtl.py --hardware ../Fault_V2_Diamond/fault-v --vivado D:/Xilinx/Vivado/2022.2/bin
```

The CPU differential uses the deployed project's pinned CPU RTL and a testbench instruction-memory interface. The run compares every observed commit and the termination record against a hand-calculated golden and the independent Python subset. Evidence is saved by run ID. The test scope is CPU RTL simulation.


## Fault-V 1.0 SoC and benchmark checks

```powershell
$gcc = '/mnt/e/Codex/fault-v-ecosystem/.tooling/gnu-riscv/usr/bin/riscv64-unknown-elf'
$hw = '../Fault_V2_Diamond/fault-v'
$vivado = 'D:/Xilinx/Vivado/2022.2/bin'
python -B tests/run_soc_dma.py --hardware $hw --vivado $vivado --gcc-prefix $gcc
python -B tests/run_v1_cnn.py --hardware $hw --vivado $vivado
python -B tests/run_external_cores.py --vivado $vivado
```

The external doctor reads pinned objects from the local .tooling/cores caches. Consult
the K1 report for the revisions, scope and evidence. B0–B2 execute the original FPGA
demo fixtures. The ASIC integration uses the ecosystem-built firmware via UART.

## K2 local firmware and replay

```powershell
python -B fv.py firmware pack --target fv1-asic-core --elf firmware.elf --output firmware.fvp
python -B fv.py firmware inspect firmware.fvp --target fv1-asic-core
python -B fv.py sim run firmware.fvp --target fv1-asic-core --trace run.jsonl
python -B fv.py sim replay firmware.fvp --target fv1-asic-core --trace run.jsonl
```

The example runner builds the ISA tour with the pinned GNU compiler and checks its outputs. The directed differential and Spike commands are recorded in the K2 report. Use fresh output names for package and trace writes.

[Architecture](ARCHITECTURE.md) | [Local runbook](docs/RUNBOOK.md) | [Compatibility](COMPATIBILITY.md) | [Limitations](LIMITATIONS.md) | [Release notes](RELEASE_NOTES.md)
