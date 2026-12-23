# 2.0 default target → second target compatibility and migration

Second target `fv2-pynq-h2t-k4_62`: manifest sha256 `bb8c0138…cc6c`, hardware commit `adf656b`, bitstream build commit `2dd5595`, manifest commit `ea5d701`, owner-approved in hardware ADR-0035 and ADR-0038, 62.5 MHz. It is `ACTIVE` since 2026-12-19 (ADR 0045). Until 2026-12-23 the manifest was `52f4c761…6276` at `80e8693`; only the firmware differs ([ADR 0058](../adr/0058-repin-fixed-firmware.md)). `fv2-pynq-k4_75` stays the default.

- Staging check: `k7-v2-h2t-target-staging-20261223T094355Z-5acbc09b` (23 independent checks).
- Field diff: `k7-v2-h2t-compatibility-20261223T110856Z-1fbdef5a` (`diff.json`). The default lock entry is byte-equal to the baseline commit.

## Compatibility matrix

| Area | `fv2-pynq-k4_75` | `fv2-pynq-h2t-k4_62` | Compatible |
| --- | --- | --- | --- |
| Base ISA | `rv32i_zmmul`, no CSRs, no interrupts | `rv32im_zicsr`: adds DIV/DIVU/REM/REMU, Zicsr, M and U mode, PMP 16 entries, no S-mode | k4_75 images run on H2T (the manifest says fw2 rv32i_zmmul images run as a subset); H2T code that uses divide, CSRs or traps does not run on k4_75 |
| Trap behaviour | every trap halts | halt-on-trap is ON at reset (CSR `0x7C0` bit 0) with the same halt causes; software may clear it to take precise traps | Same in halt mode, except the sequencer cases below |
| Halt causes | 1–10 | Same codes | Yes |
| Custom-0 | 12 ops | Same 12 ops, encodings and semantics | Yes |
| Memory map | IMEM, DMEM, scratchpad, program status, sequencer MMIO, stream I/O | Same six regions at the same addresses, plus CLINT `0x02000000`, PLIC `0x0C000000`, UART `0x20000100`, GPIO `0x20000200` | Superset. On this board GPIO input is tied to 0 and there is no UART RX pin, so those PLIC sources never fire |
| Boot | AXI-Lite word loader, base `0x43C00000` | Same PL wrapper, register map and boot sequence | Yes |
| Identity registers | ID `0xF2B00100`, CAND_ID 4, PARAMS `0x90083128` | Same values | The registers cannot tell the two bitstreams apart; the bit/HWH hashes can |
| Certificate unit | SEQ_CERT=0 | SEQ_CERT=0 | Same: no certificate path on either board build |
| Numeric | `faultv2-int8-causal-conv1d-v0` | Same id, spec and oracle | Yes |
| Stream / counters | declared in the manifest (`stream`, `counters`) | not declared; the boot is "as fv2-pynq-k4_75" | Runners must take the stream and counter layout from the default manifest and say so in the receipt |
| Clock | 76.92 MHz | 62.5 MHz (the 16-entry PMP match limits Fmax) | Board cycle counts are host-paced on both; no throughput claim |
| RTL sources | 36 | 41: 29 identical blobs, 7 k4_75 files replaced by `v2/rtl/h2t/` versions (CPU, control FSM, IO, MMIO, sequencer, SoC), 5 new (CSR, CLINT, PLIC, divider, PMP) | Runners that check a fixed source tail must use each target's own list |

### Sequencer cases that differ in halt mode (hardware `v2/spec/h2t_arch.md` §2 at `80e8693`)

The hardware spec lists nine. Cases 1–6 are latent H2 defects; no registered model, fv2c output or FaultOS path triggers any of the nine.

1. Configuration store below `+0x400` while busy: H2 acknowledges and drops it, H2T answers a bus error and writes nothing.
2. Store to `+0x408`/`+0x40C` without the certificate unit: H2 acknowledges, H2T answers unmapped and halts with store_access (7). So CERT firmware (B9) halts at boot on this target.
3. Engine access at word ≥ 5120 or a RANGE descriptor error: H2T sets `bus_err` and the sticky ENGINE/RANGE error (4/2).
4. Cancel during a CERT FC2 fallback: H2T aborts with a cancelled result.
5. DENSE_BUF completion after a failed CERT command or an EPOCH: H2T publishes no stale logits.
6. Run that uses a layer-table field never written since reset: undefined on H2, 0 on H2T.
7. `+0x8C0` read / `+0x410` write: H2T implements the IRQ flags and acknowledge.
8. CLINT, PLIC, UART RX `0x20000108` and GPIO change flags `0x20000208`: unmapped on H2, real registers on H2T.
9. The H2T-4 sequencer context words (`+0x200..+0x260`, `+0x300..+0x33C` stores, `+0x8C4` and `+0xB00..+0xB3C` loads): ignored or zero on H2, applied or returned on H2T. This build therefore already carries the save/restore registers planned for INT04 (hardware ADR-0032 "INT04 multi-model request"), so INT04 may be retried on this target once their semantics are confirmed against h2t_arch §6.2.

FaultSim and the H2T functional model must model or explicitly mask every one of these cases, not only 1 and 2. The HAL init checks must still block cases 3 and 6.

## Affected modules and migration plan

| Module | Change before `ACTIVE` | Rows |
| --- | --- | --- |
| Runners (tests/run_v2_*.py) | Take `--target`; check each target's own RTL source list; take stream/counter layout from the default manifest for H2T | SDK07, NN06, CC08, OS03, DBG05 |
| FaultSDK | Same fw2 images; optional `-march=rv32im_zicsr` for H2T-only code (divide, CSR, traps) | SDK07, SDK08 |
| FaultSim | Zicsr, M/U traps (mtvec/mepc/mcause/mtval, halt-on-trap CSR), CLINT timer, divide; the nine sequencer cases; explicit refusal for anything not modelled (PMP, PLIC) | SIM rows, INT01 |
| FaultCC | The bound fw2 firmware and the numeric files are byte-equal to k4_75's. The bound `fv2c.py` is the same for both targets since ADR 0058. It has four compile-time rejections (conv0 stride not a multiple of 4; ring frame bytes ≥ 256; layer k/s/cout/g wider than the sequencer fields; certified head with hidden size ≠ 16), which FaultCC also enforces itself (72d2c10). Certified heads stay refused | CC08 |
| FaultNN | Pass criterion unchanged (independent integer reference) | NN06 |
| FaultOS | Cooperative runtime and sequencer HAL unchanged in halt mode; the O02 preemptive kernel (ADR 0039) becomes a board candidate; context save/restore for INT04 after a semantics check | OS03, O02, INT04 |
| FaultDebug | Same bus; no physical single-step | DBG05 |
| FaultLab | Receipts must name this target's id, contract hash and hardware commit (`v2_linkage`) | LAB rows |

Board runs on this target follow its manifest's scope and need the owner's approval for each session. The hardware's own board run (2026-12-19) is recorded in the manifest. The ecosystem still needs its own board run of the ported paths before activation.
