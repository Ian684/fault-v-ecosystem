# K8 · Integration evidence

State on 2026-12-23: all 12 required rows of K8 pass. [Acceptance matrix](ACCEPTANCE.csv). The text below was written during the work. Where it says that something is open or in progress, that was so on the day of the runs it cites.

## Scenario A · General developer

FaultSDK built a new C program from the standard command line. The same package replayed in FaultSim, stopped at `main` in FaultDebug and matched the expected UART, GPIO and DMA observations in two pinned v1 ASIC RTL boots. The debugger verified eight initialized bytes and a single step. The RTL bench rejected a bad CRC and its captured waveform was parsed again. [Source](../../examples/scenario-a/main.c) · [Run receipt and tool logs](../../evidence/k8-scenario-a-v1-20261204T120828Z-9ccde073/receipt.json)

```powershell
.tooling/fault-debug-env/Scripts/python.exe -B tests/run_scenario_a.py --hardware ../Fault_V2_Diamond/fault-v --vivado D:/Xilinx/Vivado/2022.2/bin
```

Scenario A remains partial. The remaining chain requires an approved 2.0 programming path, physical-board receipt and independent results verification.

The clean checkout exposed random GNU assembly object names in the ELF string table. The SDK now uses fixed object names. Two independent builds from the same commit produced matching FVP, ROM and UART hashes, and each booted twice in v1 RTL. The same checkout ran 29 host tests on Windows and 29 in WSL Ubuntu. [Earlier ELF difference](../../evidence/k9-sdk-strtab-20261204T121229Z-98564840/receipt.json) · [Reproduction](../../evidence/k9-scenario-a-repro-20261204T121244Z-fcdff729/receipt.json)

The Studio workflow builds the same C source, then runs the exact resulting package in FaultSim. Chromium compared the complete execution output with the CLI, including 98 retired instructions, GPIO 14, UART A and program status 1. The package matches the 32-test clean-checkout rerun and its two RTL boots. [Browser build and execution](../../evidence/k6-studio-compiler-20261207T131827Z-099cec86/receipt.json) · [Clean-checkout reference](../../evidence/k9-scenario-a-repro-20261207T125818Z-201008fc/receipt.json)

## Scenario B · Full speech and bearing models

The standard opset-13 ONNX graphs were exported from the frozen native artifacts and re-imported by FaultCC. The ONNX reference evaluator, independent model oracle, FaultSim and all v1 ASIC RTL boots agree on every logit and class. Each model used one tune input and booted twice in RTL. The two original RTL logs remain intact. Replay uses the CRC boundary and explicit termination records to identify each boot. [ONNX comparison](../../evidence/k8-scenario-b-onnx-20261204T124840Z-3f7b994a/receipt.json) · [End-to-end audit](../../evidence/k8-scenario-b-audit-20261207T033622Z-0be05637/receipt.json)

The speech ELF has 3,496 bytes of code, 12,272 bytes of zeroed DMEM and 144 bytes of initialized DMEM. It places 3,072 parameter bytes alongside the 864-byte working area in scratch. The loader transfers parameter and sample bytes over the existing lab GPIO pins and returns logits over UART. A separate K4 FIFO build ran both models twice on the PYNQ-Z2. [Speech board receipt](../../evidence/k8-k4-physical-b-20261207T063605Z-1ae4f8dd/receipt.json) · [Bearing board receipt](../../evidence/k8-k4-physical-b-20261207T063350Z-0b2fc460/receipt.json) · [ADR 0018](../adr/0018-exact-onnx-and-v1-gpio.md)

## Scenario C · Concurrent runtime

Each of two v1 RTL boots covered 8 standalone speech inputs, 12 standalone bearing inputs, 128 joint inputs per classifier and 1,024 non-AI dispatches. A dedicated recovery image completed twice in v1 RTL. The audit recomputes the FaultOS status, tasks and memory views and checks the recovery contract and traffic. K4_75 also completed two physical workload boots and two separate physical fault recovery boots. Studio verifies and presents both captures. [Workload board receipt](../../evidence/k8-k4-physical-c-20261207T064515Z-7c1e97df/receipt.json) · [Recovery board receipt](../../evidence/k8-k4-physical-c-20261207T064802Z-21ba805b/receipt.json) · [Studio browser receipt](../../evidence/k6-studio-demo-20261207T065014Z-ebb46663/receipt.json) [Workload and recovery audit](../../evidence/k8-scenario-c-audit-20261204T125335Z-43cc6499/receipt.json)

## Scenario D · Research pipeline

Independent B3 reruns match the upstream flat and GAP full-recompute summaries, including the 16 window cycles and classifications for each model. Three external PicoRV32 settings also have independent FPGA synthesis receipts and audited Pareto outputs. [B3 comparison](../../evidence/k5-g3-dense-match-20261204T125335Z-6f1089bc/receipt.json) · [FPGA design exploration](../../evidence/k5-sweep-validation-20261204T115706Z-3fc48091/receipt.json)

FaultStudio presents the audited G6 head-cycle medians and the G7 LUT/estimated-latency frontier. Chromium checked the rendered values and scope labels. The reader rejected altered copies of a receipt, a G6 RTL log and the recomputed G7 results. [Browser receipt](../../evidence/k6-studio-demo-20261207T103123Z-eff86fe6/receipt.json) · [Rejection receipt](../../evidence/k8-studio-d-negative-20261207T103144Z-ea60db51/receipt.json)

All parts of the scenario are complete since 2026-12-23:

| Part | Where it is recomputed |
|---|---|
| Strong baselines | [LAB04 report](LAB04_REPORT.md): six baselines on 30 ECG patients, registered before the run |
| Ablation | G10 on speech and G10b on ECG (row LAB11) |
| PPA | H2 ([ADR 0033](../adr/0033-g9-gate-e41-e43-audit.md), [ADR 0035](../adr/0035-g9-e44-e45-audit.md)) and H2C ([ADR 0053](../adr/0053-h2c-core-signoff-audit.md), [ADR 0056](../adr/0056-h2c-final-chip-audit.md)); routed layouts, no silicon |
| Design-space exploration | 13 registered FPGA configurations (G7), the layout trials (G9 E44), the H2 routing history (row LAB12) |

## Integration rejection controls

Five actual CLI controls rejected an incompatible fixed-ROM target, a stale package contract, a trace tied to another package, an invalid step budget and a conflicting ONNX rounding constant. A board bitstream and epoch are needed for the remaining rejection coverage. [Raw commands and diagnostics](../../evidence/k8-negative-20261207T034944Z-290f4896/receipt.json)

The SDK transport retest additionally rejected four copies with fresh digests but wrong identities or evidence levels. They changed the bundle contract, package identity, or execution scope, or relabelled the original XSim receipt as board evidence. The unchanged UART packet and original two RTL boots passed. [Transport retest](../../evidence/k6-sdk-transport-20261207T103949Z-cbcf2f32/receipt.json)

## Shared physical board coverage · INT06

An independent NumPy implementation reconstructed the frozen INT8 stream from the official held-out WAV files. It compared every board logit and class, recomputed CRCs and verified per-segment counters and boot markers against archived PYNQ-Z2 G8 records. K4_75 recorded 12,000 distinct windows. Stress covered 710 segments in 1,801.8 seconds with 1,420,000 predictions, including 1,408,000 replays. No differences were found. This receipt covers Claude’s pinned research image. [Board audit](../../evidence/k8-g8-board-audit-20261207T035848Z-d94c4f0d/receipt.json) · [Board handoff](../coordination/BOARD_HANDOFF.md)

The independent G7 audit reconciled 13 candidate rows, nine valid under the archived comparison criteria, and the C01/C02/C06 speech-latency/LUT frontier. These figures use simulation cycles and routed frequency estimates. The CWRU figures retain pilot scope. [Independent G7 audit](../../evidence/k8-g7-dse-audit-20261207T090349Z-628db0de/receipt.json)
