# Local development snapshot

Release status is `IN_PROGRESS`. The local release check reports `RELEASE_BLOCKED`. [Status](STATUS.md)

- FaultSim and FaultSDK cover the pinned v1 UART boot path, v1 MMIO, DMA and DOT4. FaultCC and FaultNN connect frozen speech and bearing graphs to generated C, FaultSim and v1 RTL. With `--backend engine` the speech network answers a 0.512 s window in 0.325 s at 25 MHz, input included (RTL simulation, ADR 0054).
- FaultOS runs the two AI workloads and a non-AI monitor on the cooperative runtime. FaultDebug inspects functional traces and recorded v1 RTL waveforms.
- FaultLab records paired simulator evidence and FPGA synthesis exploration. The shared PYNQ-Z2 G8 archive was independently checked against the complete board result stream.
- Two 2.0 targets are ACTIVE: `fv2-pynq-k4_75` (default) and `fv2-pynq-h2t-k4_62`. `fv v2` builds user C, compiles the four frozen models, simulates, debugs, and prepares and checks board bundles. Both targets passed their full case lists on a PYNQ-Z2. `fv v2 prove` shows for one compiled image that it equals its model for every input (ADR 0051).
- FaultLab recomputes the G10 speech and G10b ECG experiments, their board runs, the G9 H2 sign-off and the final H2C chip from raw records and layout files. Unsupported hypotheses are reported as such.
- `fv lab release-check --explain` lists what blocks a release and who it waits for. The owner board attestation has a format and a checker (ADR 0047). The owner approved the format on 2026-12-22; the attestation itself follows the last board session.
- The local showcase and operation animation are available offline. The loopback workbench provides live simulator jobs and verifies complete ONNX SDK builds for two frozen models. [Showcase](packages/fault-studio/dist/showcase.html) · [Operation animation](evidence/k6-studio-animation-20261207T131655Z-f8971dcd/operation.webp)

[Runbook](docs/RUNBOOK.md) · [Compatibility](COMPATIBILITY.md) · [Limitations](LIMITATIONS.md) · [Architecture](ARCHITECTURE.md) · [Final report](FINAL_REPORT.md)
