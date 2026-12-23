# Limitations

- FaultSim has a clock for `fv1-asic-core` only. Its rules were compared with RTL runs, not with a chip. For the 2.0 targets it is functional, and cycle counts come from named RTL or board runs. [ADR 0054](docs/adr/0054-engine-backend-and-clocked-faultsim.md) · [K2 report](docs/acceptance/K2_REPORT.md)
- The DOT4-engine backend of FaultCC (`--backend engine`) was checked in RTL simulation. No board has run its programs; the board runs of the engine itself used the G10 firmware.
- The v1 ASIC integration fits the specific UART loader and memory map. Scenario B uses an instrumented GPIO laboratory harness to feed full-model parameters, and checks one tune input per model. The fixed-ROM FPGA image has four built-in demo cases. [Target compatibility](COMPATIBILITY.md) · [Scenario B](docs/acceptance/K8_REPORT.md)
- FaultOS is cooperative on every target except `fv2-pynq-h2t-k4_62`, where a separate small kernel shows timer preemption. A callback that never returns can stall dispatch. Logical ready-queue waiting counts intervening dispatches. Hardware engine waiting is a separate state. [Runtime design](docs/adr/0013-v1-cooperative-runtime.md)
- The frozen primary speech flat candidate misses its quantization accuracy limit. Paderborn’s limited held-out bearing groups leave wide uncertainty. Historical ASIC evidence uses the archived flow and measurement conditions. [Research and data handoff](docs/coordination/HANDOFF.md) · [K5 report](docs/acceptance/K5_REPORT.md)
- Both 2.0 targets are ACTIVE and scenarios A–C ran on a real board. The results hold for the models, inputs and bitstreams named in the receipts. [Integration report](docs/acceptance/K8_REPORT.md)
- Both 2.0 targets use the firmware with the corrected sample counter (`adf656b`). This project checked streams past 2^32 samples (74 hours at 16 kHz) in simulation only, starting shortly before the limit. The one board run past the limit belongs to the hardware project. [ADR 0058](docs/adr/0058-repin-fixed-firmware.md)
- The 2.0 board targets have no certified early exit (`SEQ_CERT=0`), no debug module and, on `fv2-pynq-k4_75`, no interrupts. Certified output is checked in simulation only.
- The PTB-XL ECG models almost never recognise the HYP class (0 and 8 of 392 windows). The overall accuracy of about 68% hides this. Exact agreement between the board and the reference says nothing about model accuracy.
- The G9 H2 sign-off is a routed layout at the TT corner and 25 MHz. SS fails at 25 MHz, 50 MHz was not met, and no chip was made. Energy numbers are tool estimates.
- The H2C chip is a finished layout study. The shuttle's precheck refuses its OpenRAM macros, so it cannot be submitted as it is. We did not run DRC, extraction or timing again. [ADR 0056](docs/adr/0056-h2c-final-chip-audit.md)
- The comparison with other cores (LAB04) counts clock cycles, not time or energy. B4 and B5 have a memory that answers after one cycle, which favours them, and B3 and B4 run plain C. On `ecg5_gap` at hop 32, B5 is as fast as the 2.0 SoC. [LAB04 report](docs/acceptance/LAB04_REPORT.md)
- `fv v2 prove` covers one compiled image and one stream length. The RTL is not part of the proof. [ADR 0051](docs/adr/0051-proof-for-every-input.md)
- Speech overhead records cover five speakers. There is no fourth dataset, no 100 MHz run and no measured energy.
- The board relay was reviewed by an AI with its own tests, not by a human security reviewer.
- The link between the board runs and the owner's board rests on the owner's statement of 2026-12-23. The device record identifies the board of that day only. [ADR 0047](docs/adr/0047-board-attestation.md)
- The acceptance ledger records the scope of every current result. [Acceptance matrix](docs/acceptance/ACCEPTANCE.csv)
