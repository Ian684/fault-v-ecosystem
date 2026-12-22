# Fault-V Ecosystem

Local development repository for FaultSim, FaultSDK, FaultNN, FaultCC, FaultOS, FaultDebug, FaultLab and FaultStudio. The v1 snapshots are derived from hardware Git objects at the frozen commit. Inspect current acceptance and validation limits in STATUS.md and docs/acceptance/ACCEPTANCE.csv.

Run from the repository root with Python 3.11 or later.

```powershell
python fv.py doctor --json
python fv.py contract inspect --target fv1-asic-core
python fv.py contract verify --hardware ../Fault_V2_Diamond/fault-v
python tests/run_unit_tests.py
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

## Build a program, run it and replay the trace

This needs only Python and a RISC-V GCC (`riscv64-unknown-elf-gcc`; on Windows the one in WSL: `Ubuntu-D`, or the distribution that `FAULT_V_WSL` names). No Vivado, board or hardware checkout.

```powershell
python -B fv.py firmware build --target fv1-asic-core --source examples/soc-dma/main.c --output-dir .tooling/demo
python -B fv.py sim run .tooling/demo/firmware.fvp --target fv1-asic-core --trace .tooling/demo/run.jsonl
python -B fv.py sim replay .tooling/demo/firmware.fvp --target fv1-asic-core --trace .tooling/demo/run.jsonl
```

`firmware build` compiles, links and packs one C file. An ELF from elsewhere goes through `firmware pack` and `firmware inspect`:

```powershell
python -B fv.py firmware pack --target fv1-asic-core --elf firmware.elf --output firmware.fvp
python -B fv.py firmware inspect firmware.fvp --target fv1-asic-core
```

Output folders and files must not exist yet. `tests/run_sdk_examples.py` builds the ISA tour in `examples/isa-tour` and compares it with RTL (needs Vivado). The directed differential and Spike commands are in the K2 report.

[Architecture](ARCHITECTURE.md) | [Local runbook](docs/RUNBOOK.md) | [Compatibility](COMPATIBILITY.md) | [Limitations](LIMITATIONS.md) | [Release notes](RELEASE_NOTES.md)
