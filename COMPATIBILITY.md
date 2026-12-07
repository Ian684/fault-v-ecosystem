# Target compatibility

| Module | `fv1-asic-core` | `fv1-fpga-demo` | Fault-V 2.0 |
| --- | --- | --- | --- |
| FaultSim | CPU, custom arithmetic, UART, memory, DMA and DOT4 checked in RTL | CPU and custom arithmetic checked in RTL, original CNN cases reproduced | Awaiting the adopted target contract |
| FaultSDK | GCC RV32I/ILP32, `.fvp`, Harvard linker and UART loader checked in RTL | Existing image uses fixed ROM. The generic firmware builder rejects it | Awaiting the adopted target and deployment bundle |
| FaultNN | Scalar and packed operators, and streamed INT8 workloads checked against independent results | Existing demo workload only | Awaiting the adopted backend |
| FaultCC | Exact ONNX import for four frozen Conv1D graphs. Three deployments checked in FaultSim and RTL. CLI builds and explains the v1 SDK package | Fixed-ROM profile returns an unsupported-target error | Awaiting the adopted backend and matching board run |
| FaultOS | Cooperative runtime and interleaved speech, bearing and monitor tasks checked in RTL | No runtime deployment to the fixed ROM | Awaiting the adopted target and matching board run |
| FaultDebug | Functional snapshots, scripted debugging, recorded RTL waveform and profiler | Legacy fixed-ROM evidence is separate | Awaiting the adopted trace and counter contract |
| FaultLab | Pinned v1 and external-core simulation, FPGA synthesis exploration, archived H0/H1 | Original demo and artifact identity verified | Committed research archives audited separately, including the G8 board stress run |
| FaultStudio | Local showcase, recorded waveform, live FaultSim and full-network ONNX SDK builds for two pinned models | Fixed-ROM capability reported by the workbench | Awaiting matching SDK board preparation and ingestion |

The v1 ASIC column records simulation and RTL results for the pinned core. The v1 FPGA column describes the original fixed-ROM demo and its committed sources. G8 stress evidence covers Claude’s separate K4_75 image. [Target lock](contracts/target.lock.json) · [Acceptance matrix](docs/acceptance/ACCEPTANCE.csv) · [Board handoff](docs/coordination/BOARD_HANDOFF.md)
