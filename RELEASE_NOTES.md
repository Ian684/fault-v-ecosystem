# Local development snapshot

Release status is `IN_PROGRESS`. The local release check reports `RELEASE_BLOCKED`. [Status](STATUS.md)

- FaultSim and FaultSDK cover the pinned v1 UART boot path, v1 MMIO, DMA and DOT4. FaultCC and FaultNN connect frozen speech and bearing graphs to generated C, FaultSim and v1 RTL.
- FaultOS runs the two AI workloads and a non-AI monitor on the cooperative runtime. FaultDebug inspects functional traces and recorded v1 RTL waveforms.
- FaultLab records paired simulator evidence and FPGA synthesis exploration. The shared PYNQ-Z2 G8 archive was independently checked against the complete board result stream.
- The local showcase and operation animation are available offline. The loopback workbench provides live simulator jobs and verifies complete ONNX SDK builds for two frozen models. [Showcase](packages/fault-studio/dist/showcase.html) · [Operation animation](evidence/k6-studio-animation-20261207T131655Z-f8971dcd/operation.webp)

[Runbook](docs/RUNBOOK.md) · [Compatibility](COMPATIBILITY.md) · [Limitations](LIMITATIONS.md) · [Final report in progress](FINAL_REPORT.md)
