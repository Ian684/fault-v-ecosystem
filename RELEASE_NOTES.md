# Local release

All 80 required rows of the acceptance matrix pass. The local release check decides `RELEASE_CANDIDATE` from the ledger, the evidence and the owner's board attestation. The owner approved the final report on 2026-12-23, so the ecosystem state is `ECOSYSTEM_COMPLETE`. The `main` branch was pushed to [GitHub](https://github.com/Ian684/fault-v-ecosystem) the same day; there is no tag or GitHub release. [Status](STATUS.md)

- FaultSim and FaultSDK cover the pinned v1 UART boot path, v1 MMIO, DMA and DOT4. FaultCC and FaultNN connect frozen speech and bearing graphs to generated C, FaultSim and v1 RTL. With `--backend engine` the speech network answers a 0.512 s window in 0.325 s at 25 MHz, input included (RTL simulation, ADR 0054).
- FaultOS runs the two AI workloads and a non-AI monitor on the cooperative runtime. FaultDebug inspects functional traces and recorded v1 RTL waveforms.
- FaultLab records paired simulator evidence and FPGA synthesis exploration. The shared PYNQ-Z2 G8 archive was independently checked against the complete board result stream.
- Two 2.0 targets are ACTIVE: `fv2-pynq-k4_75` (default) and `fv2-pynq-h2t-k4_62`. `fv v2` builds user C, compiles the four frozen models, simulates, debugs, and prepares and checks board bundles. Both targets passed their full case lists on a PYNQ-Z2. `fv v2 prove` shows for one compiled image that it equals its model for every input (ADR 0051).
- FaultLab compares six baselines with the 2.0 SoC on the ECG signals of 30 patients. The 2.0 SoC needs fewer clock cycles in 23 of 24 comparisons and ties one; the strongest external core needs 6.36 times its cycles in the primary cell. The baseline runs were repeated on the PYNQ-Z2 with the same words and cycles. [LAB04 report](docs/acceptance/LAB04_REPORT.md)
- FaultLab recomputes the G10 speech and G10b ECG experiments, their board runs, the G9 H2 sign-off and the final H2C chip from raw records and layout files. Unsupported hypotheses are reported as such.
- `fv lab release-check --explain` lists what blocks a release and who it waits for. The owner approved the format of the board attestation on 2026-12-22 and gave the attestation for 15 board runs on 2026-12-23, after both 2.0 targets moved to the fixed firmware (ADR 0047, ADR 0058).
- The local showcase and operation animation are available offline. The loopback workbench provides live simulator jobs and verifies complete ONNX SDK builds for two frozen models. [Showcase](packages/fault-studio/dist/showcase.html) · [Operation animation](evidence/k6-studio-animation-20261207T131655Z-f8971dcd/operation.webp)

[Runbook](docs/RUNBOOK.md) · [Compatibility](COMPATIBILITY.md) · [Limitations](LIMITATIONS.md) · [Architecture](ARCHITECTURE.md) · [Final report](FINAL_REPORT.md)
