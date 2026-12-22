# Limitations

- FaultSim reports functional retirement and MMIO behavior. Cycle measurements in the reports come from named RTL or board runs with explicit boundaries. [K2 report](docs/acceptance/K2_REPORT.md)
- The v1 ASIC integration fits the specific UART loader and memory map. Scenario B uses an instrumented GPIO laboratory harness to feed full-model parameters, and checks one tune input per model. The fixed-ROM FPGA image has four built-in demo cases. [Target compatibility](COMPATIBILITY.md) · [Scenario B](docs/acceptance/K8_REPORT.md)
- FaultOS is cooperative on every target except `fv2-pynq-h2t-k4_62`, where a separate small kernel shows timer preemption. A callback that never returns can stall dispatch. Logical ready-queue waiting counts intervening dispatches. Hardware engine waiting is a separate state. [Runtime design](docs/adr/0013-v1-cooperative-runtime.md)
- The frozen primary speech flat candidate misses its quantization accuracy limit. Paderborn’s limited held-out bearing groups leave wide uncertainty. Historical ASIC evidence uses the archived flow and measurement conditions. [Research and data handoff](docs/coordination/HANDOFF.md) · [K5 report](docs/acceptance/K5_REPORT.md)
- Both 2.0 targets are ACTIVE and scenarios A–C ran on a real board. The results hold for the models, inputs and bitstreams named in the receipts. Scenario D still lacks the formal external-core comparison (LAB04) and the H2C sign-off (INT05). [Integration report](docs/acceptance/K8_REPORT.md)
- The 2.0 board targets have no certified early exit (`SEQ_CERT=0`), no debug module and, on `fv2-pynq-k4_75`, no interrupts. Certified output is checked in simulation only.
- The PTB-XL ECG models almost never recognise the HYP class (0 and 8 of 392 windows). The overall accuracy of about 68% hides this. Exact agreement between the board and the reference says nothing about model accuracy.
- The G9 H2 sign-off is a routed layout at the TT corner and 25 MHz. SS fails at 25 MHz, 50 MHz was not met, and no chip was made. Energy numbers are tool estimates.
- Speech overhead records cover five speakers. There is no fourth dataset, no 100 MHz run and no measured energy.
- The board relay was reviewed by an AI with its own tests, not by a human security reviewer.
- The owner board attestation and the final release approval remain open. The acceptance ledger records the scope of every current result. [Acceptance matrix](docs/acceptance/ACCEPTANCE.csv)
