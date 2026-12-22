# Architecture

Fault-V Ecosystem is the software around the Fault-V RISC-V cores. It turns a model or a C program into firmware, runs it in simulation, RTL and on a board, and checks the results against independent references. The hardware (RTL, bitstreams, physical design) lives in a separate repository and is read only at pinned commits.

```mermaid
flowchart LR
  subgraph inputs
    onnx[ONNX model]
    c[C program]
  end
  onnx --> CC[FaultCC]
  NN[FaultNN kernels] --> CC
  CC --> SDK[FaultSDK]
  c --> SDK
  OS[FaultOS] --> SDK
  SDK --> pkg[firmware package or load list]
  pkg --> Sim[FaultSim]
  pkg --> RTL[pinned RTL]
  pkg --> Board[PYNQ-Z2]
  Sim --> trace[traces and results]
  RTL --> trace
  Board --> trace
  trace --> Debug[FaultDebug]
  trace --> Lab[FaultLab]
  Lab --> ev[evidence and acceptance ledger]
  ev --> Studio[FaultStudio]
```

## Packages

| Package | Does | Main interface |
| --- | --- | --- |
| [FaultSim](packages/fault-sim/README.md) | Functional model of the v1 and 2.0 SoCs; retirement cycles for v1 firmware | `fv sim`, `fv v2 sim` |
| [FaultSDK](packages/fault-sdk/README.md) | Startup code, HAL, linker scripts, packaging, board bundles | `fv firmware`, `fv board`, `fv v2 build`, `fv v2 board-prepare`, `fv v2 board-ingest` |
| [FaultNN](packages/fault-nn/README.md) | Integer kernels and the streaming reference | C headers, `fv nn select` |
| [FaultCC](packages/fault-cc/README.md) | Imports ONNX, plans memory, lowers to v1 C or to the 2.0 sequencer format | `fv cc`, `fv v2 compile` |
| [FaultOS](packages/fault-os/README.md) | Cooperative runtime and accelerator job HALs; preemptive kernel for the h2t target | C headers, `fv os` |
| [FaultDebug](packages/fault-debug/README.md) | Scripted simulator debugging, trace comparison, waveform and board-trace profiles | `fv debug`, `fv v2 debug` |
| [FaultLab](packages/fault-lab/README.md) | Paired statistics, PPA and DSE checks, evidence index, release check | `fv lab` |
| [FaultStudio](packages/fault-studio/README.md) | Local workbench and showcase | `packages/fault-studio/serve.py`, JSON routes under `/api/` |

`fv.py` is the only command line entry point. FaultStudio starts the same commands or calls the same checking functions; it does not have its own copies of the results.

## Targets and contracts

`contracts/target.lock.json` pins every target by contract hash and hardware commit. Commands take an explicit `--target` and refuse an unknown target, a changed contract, or firmware built for another target.

| Target | Loading | Accelerator use |
| --- | --- | --- |
| `fv1-asic-core` | UART packet with CRC-32 | DMA and DOT4 jobs from the CPU |
| `fv1-fpga-demo` | Fixed ROM, no user firmware | Original demo only |
| `fv2-pynq-k4_75` (default 2.0) | AXI loader on the PYNQ-Z2 | Layer sequencer with streaming reuse |
| `fv2-pynq-h2t-k4_62` | AXI loader on the PYNQ-Z2 | As above, plus timer interrupts and sequencer context save |

## Data flow and evidence

1. A build writes the image and a manifest with the hashes of its inputs, tools and target.
2. A run (simulator, RTL or board) writes raw output and a `receipt.json` under `evidence/<run-id>/` with the hash of every file. Evidence is append-only; failed runs stay.
3. An audit recomputes the result from the raw files with a reference that does not share code with the implementation under test.
4. `docs/acceptance/ACCEPTANCE.csv` cites receipts by run ID and hash. `docs/research/CLAIMS.csv` does the same for research claims.
5. `fv lab release-check` recomputes the release state from the ledger, the receipts, the target lock, the H2 identity and the owner's board attestation. No count is stored in the code. [Release steps](docs/adr/0047-board-attestation.md)

## Boundaries

- The hardware repository is never modified from here. Changes to interfaces are requested through [the handoff file](docs/coordination/HANDOFF.md).
- Board sessions need the owner's approval each time. The transport is a signed relay through a shell that the owner opens ([ADR 0044](docs/adr/0044-board-relay-through-owner-root-shell.md)).
- FaultStudio listens on the loopback address only. Requests that start work need the token of the running service.

Design decisions are in [docs/adr](docs/adr). See also [compatibility](COMPATIBILITY.md), [limitations](LIMITATIONS.md) and the [runbook](docs/RUNBOOK.md).
