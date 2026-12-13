# ADR 0023: Module port to the staged 2.0 target

Date: 2026-12-10. Status: accepted.

## Context

ADR 0022 locked `fv2-pynq-k4_75` as `APPROVED_STAGED`. Spec §144 lets the active lock change only after SDK, CC, Sim, OS, NN, Debug and Lab pass on the target. Until now every build, sim and run path refused the 2.0 entry. The owner asked for the 2.0 port and then the adopted-target evidence scope (LAB06, LAB09, LAB10). Board runs stay with the owner (manifest scope).

## Decision

1. **Opt-in, fail closed.** `fv v2 build|compile|sim|debug` accept the 2.0 target only with `--allow-staged-target` while its lock status is not `ACTIVE`; without it they return `UNSUPPORTED_TARGET`. Every v1 path and `load_profile` are unchanged.
2. **SDK** (`packages/fault-sdk/build_v2.py`): rv32i_zmmul images from the locked manifest's ABI (memory map, program status, stream I/O), a load list in the board loader's (address, word) form, and an opcode check independent of the compiler.
3. **Sim** (`packages/fault-sim`): Zmmul behind an explicit extension flag (the v1 decoder still rejects it) and a 2.0 bus with DMEM, scratchpad, program status and stream I/O. The sequencer page is an access fault: FaultSim does not model the 2.0 engine.
4. **CC** (`packages/fault-cc/lower_v2.py`): FaultCC native IR lowered to the model format of the manifest's bound compiler. The bound compiler and firmware are vendored byte for byte in `packages/fault-cc/v2_bound/` and checked against the manifest's `bound_files` before each use. Firmware variants are the bound firmware's own flags (state reuse, FAST_GAP, epoch, B6 full recompute). Certified heads (B8/B9) are refused because the locked PARAMS has SEQ_CERT=0. Software state (B7) is refused because `fv2_b7.c` is not bound.
5. **NN reference** (`packages/fault-nn/stream_v2.py`): written from the numeric contract and reading the IR. It is the pass criterion. The hardware repository's oracle is only a cross-check, so the implementation under test is never its own oracle.
6. **Debug**: `fv v2 debug` runs the existing debug session on the 2.0 bus with Zmmul. FaultSim only; no physical single-step.
7. **OS**: the FaultOS runtime is unchanged and built by the 2.0 SDK; a 2.0 `mmio.h` maps its progress markers to the stream output word. The v1 DMA/DOT4 job HAL has no engines in the 2.0 user ABI and is refused at build.
8. **Lab**: claims on 2.0 receipts must name a locked v2 target, its contract and hardware commit (`evidence_index.v2_linkage`). RTL mutations of the bound sources are studied with the NN differential harness.

All RTL evidence uses exactly the manifest's `bitstream_sources` at the hardware commit, each checked against its `git_blob_sha256`, built with Verilator. The only change is the `fv2_soc.sv` port-default patch that Verilator 5.020 needs, applied identically by every runner (the SDK receipt records the staged hash).

## Consequences

- INT01, NN06 and CC08 get 2.0 RTL evidence; LAB06, LAB09 and LAB10 get adopted-target scope. All stay PARTIAL: no 2.0 board witness yet, and the lock is still `APPROVED_STAGED`.
- Activation (`ACTIVE`) needs its own ADR once the owner has run and returned the 2.0 board receipts for the ported paths.
- The board's certificate unit is disabled on this target, so certified/class-only output is not an adopted mode here; the G6 reduced-domain audit remains the only certificate evidence.

## Evidence

| Area | Receipt |
| --- | --- |
| SDK, FaultSim, RTL | `k7-v2-sdk-20261210T100039Z-d0888f1b` (first attempt `…095930Z-0e088c7c` failed on the RTL file list, kept) |
| NN / CC, 12 cases | `k7-v2-nn-20261210T102409Z-03684fef` |
| OS | `k7-v2-os-20261210T101504Z-d1e484bb` (first attempt `…101210Z-64f64da5` ran out of bench polls, kept) |
| Debug | `k7-v2-debug-20261210T101850Z-915cbc92` (earlier `…101039Z-3c802736` lacked target identity) |
| RTL mutations | `k7-v2-mutations-20261210T103218Z-09f35889` (first study `…101820Z-502d3d12`, exit 1, kept) |
| FaultStudio 2.0 path (Chromium) | `k6-studio-v2-20261210T112443Z-f513e109` (first run `…112424Z-b9ef823d` stopped on a job-record field clash, kept) |
| Claim index | `k5-evidence-index-20261210T103846Z-68987c25` (an earlier attempt stopped on an unlinked receipt before writing anything) |

ADR 0022 point 3 ("every build, sim and run path still reject it") is superseded by point 1 above: the 2.0 paths run only with the explicit staged flag.

Activation followed in ADR 0025; point 1's opt-in flag now applies only to targets that are not ACTIVE.

## FaultCC sequencer validation (2026-12-12)

FaultCC now rejects ring frames and convolution strides at 256 or greater before emitting model JSON. The flat head also rejects `hop/S` at 256 or greater before firmware planning. These are the 8-bit fields at `f7272017:v2/rtl/state/fv2_seq.sv:86,94,109,119`. The pinned compiler maps convolution output channels to frame bytes and uses `hop/S` for flat FC1 at `v2/tools/fv2c.py:152-179`. GAP FC1 runs on the CPU.

The convolution's first input byte offset, input byte step, and output frame width must all be multiples of four. This keeps the read and write slots word-aligned as the rings wrap and avoids ALIGN (cause 3) at `v2/rtl/state/fv2_seq.sv:154,163-165,323`. The width check accepts 255 bytes, while the alignment check limits an emitted convolution frame to 252 bytes.

Windows unit suite ran 113 tests with 12 skipped. Lowered JSON matched the archived artifacts for all 12 cases across the four shipped models. [Archived cases](../../evidence/k7-v2-nn-20261210T144949Z-8bcd8c50/receipt.json)

## FaultOS sequencer init (2026-12-13)

At f7272017 the SoC has a single A port, five rings and eight entries. The HAL validates complete records before replaying the original list because f0 sets valid immediately and EPOCH clears ring contents while retaining configuration. Check every supplied base before truncation and use the final field values for spans. For P=1 the weight span is (outputs − 1) × stride + groups. Bias and raw output each take one word per output. Packed output takes one word per four outputs rounded up. Ring storage must cover the input groups and each convolution destination frame must hold its packed result.

The build must match FV_OS_SEQ_FW_BYTES to fv2c and link.ld. The default is 2048 bytes and OS03 uses 4096. Exclusive ownership remains a caller obligation because a busy store can be silently ignored. The [host trace](../../evidence/k7-os-seq-guard-host-20261213/receipt.json) covers accepted and rejected lists. RTL confirmation: two Verilator boots at f7272017 rejected all four bad lists before EPOCH, matched the expected 35 words, and all nine HAL mutants were still detected ([receipt](../../evidence/k7-v2-os-seq-20261213T121106Z-4cd8e260/receipt.json)).
