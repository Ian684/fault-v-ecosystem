# Limitations

- FaultSim reports functional retirement and MMIO behavior. Cycle measurements in the reports come from named RTL or board runs with explicit boundaries. [K2 report](docs/acceptance/K2_REPORT.md)
- The v1 ASIC integration fits the specific UART loader and memory map. Scenario B uses an instrumented GPIO laboratory harness to feed full-model parameters, and checks one tune input per model. The fixed-ROM FPGA image has four built-in demo cases. [Target compatibility](COMPATIBILITY.md) · [Scenario B](docs/acceptance/K8_REPORT.md)
- FaultOS is cooperative. A callback that never returns can stall dispatch. Logical ready-queue waiting counts intervening dispatches. Hardware engine waiting is a separate state. [Runtime design](docs/adr/0013-v1-cooperative-runtime.md)
- The frozen primary speech flat candidate misses its quantization accuracy limit. Paderborn’s limited held-out bearing groups leave wide uncertainty. Historical ASIC evidence uses the archived flow and measurement conditions. [Research and data handoff](docs/coordination/HANDOFF.md) · [K5 report](docs/acceptance/K5_REPORT.md)
- Ecosystem scenarios A–C lack matching physical-board runs. Scenario D lacks the complete shared baseline, ablation and H2 evidence. The shared Claude G8 board archive qualifies for INT06. [Integration report](docs/acceptance/K8_REPORT.md)
- Owner-approved v2 target, H2 lineage, release audit and distribution approval remain open. The acceptance ledger records the scope of every current result. [Acceptance matrix](docs/acceptance/ACCEPTANCE.csv)
