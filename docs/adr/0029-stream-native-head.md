# ADR 0029 — Consume final Conv1D frames once

Accepted locally for opt-in v1 native C lowering, 2026-12-13.

Use `python -B fv.py cc lower MODEL --format native --target fv1-asic-core --output model.c --stream-head`
(or `--format native-onnx` for the canonical export). The general ONNX classifier already
has lifetime reuse under ADR 0010. Full networks follow ADR 0012. The default C and
GPIO deployment retain the buffered implementation, including observable scratch contents.
The option preserves logits and class, not the final ring for intermediate inspection.

The caller supplies the stream length up front. Keep the first three causal histories
live throughout inference. A final frame is dead immediately after its contribution
to the head. Reuse one slot and only accumulate frames whose last sample lies in
the final window. Stride alignment of both length and window guarantees exactly
FRAMES contributions. Flat heads use the matching frame-major weight slice per
hidden unit. GAP heads sum per channel before FC1. The importer's absolute-sum
bound covers every partial sum and the final bias. Requantization stays after FC1.

## O06 comparison

[Host receipt](../../evidence/o06-20261213T125405Z-9b6ebe95/receipt.json) from
`python -B tests/run_o06.py` with the sibling main worktree's read-only tune cache
(`--cache` overrides its .tooling directory). Both modes used identical inputs,
models, FaultNN, GCC flags and target. Each default C hash and first tune case
matches the [verified archive](../../evidence/k3-cc-native-20261204T124202Z-0487f51e/receipt.json).
Three additional deterministic extensions per model exercise suffix selection
against the original hash-checked Python oracle. They are synthetic stress cases.

| Model | Scratch bytes before → after | Declared activation bytes before → after | Saved |
|---|---:|---:|---:|
| kws10_primary_flat | 864 → 368 | 884 → 448 | 49.32% |
| kws10_gap | 864 → 368 | 944 → 448 | 52.54% |
| pu3_flat | 616 → 120 | 636 → 200 | 68.55% |
| pu3_gap | 616 → 120 | 696 → 200 | 71.26% |

Count peak reserved tensor buffers at C source level. Charge all scratch plus
16 hidden bytes and all INT32 arrays (baseline flat declares one unused word,
GAP 64 bytes, streaming 64 bytes for either head). Even comparing baseline
scratch alone to all optimized buffers saves at least 48%. Exclude immutable
parameters, caller input and output, scalar temporaries, padding and control state.
This host metric excludes linked stack and makes no total SRAM, cycle, RTL, board or accuracy claim. Shorter windows
or wider heads can lose memory, so the option remains explicit.

## v1 GPIO deployment, 2026-12-17

Run `python -B tests/run_o06_rtl.py` from the Windows worktree with the FaultCC
environment, the sibling main tune cache and Ubuntu-D. The runner checks the
native `--stream-head` source against the [host rerun](../../evidence/o06-20261213T130034Z-9df12245/receipt.json).
It passes that IR to the same emitter with external parameters and GPIO input.
The default GPIO lowering remains buffered. The [first link](../../evidence/o06-rtl-20261217T012719Z-a4c18d88/receipt.json)
failed on all four models because GCC 13.2 emitted a call to `memset` for the
partial sums. The freestanding GPIO version now zeros them with a loop.

For each first tune window, verify the K3 input, manifest, model and oracle
hashes and recompute the signed logits and class with the frozen Python oracle.
Check the full UART response of each boot against those values. The Scenario B
application also checks both input CRCs. The existing SoC bench rejects a bad
boot packet before loading the same valid image twice.

Measure stack depth from the minimum observed x2 after initialization to the
DMEM top. Record each accepted scratch write by byte lane, clearing the bitmap
between boots. Require the exact contiguous footprint of staged weights followed
by the activation rings. This counts unique bytes written, including initialization.
The stack includes the application and kernels. Neither figure measures the
reduction versus a buffered RTL build. Synthetic extensions remain host-only.
