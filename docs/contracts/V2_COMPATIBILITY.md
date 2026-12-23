# Fault-V 1.0 → 2.0 target compatibility and migration

Target `fv2-pynq-k4_75`: manifest sha256 `1c6eeb44…9a25`, hardware commit `adf656b2e803`, approved by the owner in hardware ADR-0038 (manifest commit `ea5d701`). Until 2026-12-23 it was `a77f2a9a…2855` at `f7272017389a` (hardware ADR-0029). Only firmware files differ between the two ([ADR 0058](../adr/0058-repin-fixed-firmware.md)).

- Staging check: `k7-v2-target-staging-20261223T094355Z-67b43109`. It made 19 independent checks: the manifest bytes, 16 bound files, 36 bitstream source blobs, the built-source list, bit/HWH bytes, build.json, the 1.0 recovery image and the archived board identity. The hardware repository's own verify also ran as a separate check.
- Field diff: `k7-v2-compatibility-20261223T095356Z-551ee0fc` (`diff.json`).

The target is `ACTIVE` since 2026-12-10 (ADR 0025). SDK, CC, Sim, OS, NN, Debug and Lab passed on the 2.0 RTL, and the SDK, NN and OS paths passed on the board (ADR 0024). `fv v2 build|compile|sim|debug` accept it without `--allow-staged-target`. `fv` re-checks the activation receipts every time it uses the lock.

## Compatibility matrix

| Area | 1.0 (`fv1-asic-core`) | 2.0 (`fv2-pynq-k4_75`) | Compatible |
| --- | --- | --- | --- |
| Base ISA | RV32I subset, 40 instructions | Same decoder plus MUL, MULH, MULHSU, MULHU (`rv32i_zmmul`) | 1.0 code runs on 2.0; 2.0 code that uses MUL does not run on 1.0 |
| Custom-0 instructions | 12 ops | Same 12 names, semantics stated identical | Yes |
| Halt causes | 1–10 | Same codes | Yes |
| IMEM, DMEM, scratch, status | 16 KiB @0, 16 KiB @0x10000000, 4 KiB @0x10010000, status @0x20000000 | Same | Yes |
| UART, GPIO, DMA, accelerator MMIO | Declared | Not declared | No: 1.0 HAL drivers must fail closed on 2.0 |
| Sequencer MMIO, stream I/O | Not present | 0x20001000 (4 KiB) and 0x20002000 (16 B) | New in 2.0 |
| Boot | UART frame with CRC-32 (ASIC); fixed ROM (FPGA demo) | AXI4-Lite word loader, images as word lists | No: needs a new packager and loader |
| Numeric | INT8 custom ops, CNN quantization PENDING | `faultv2-int8-causal-conv1d-v0`: RQNT8 rounding, causal epoch, hop multiple of stride | Superset with fixed rules |
| Output | UART / program status | Per-hop record `0xF2000000\|hop`, K logits, class; PL CRC and counters | New |
| Board | PYNQ-Z2 1.0 demo overlay | PYNQ-Z2 K4_75 (bit `c7637854…`, HWH `c3b4206e…`); restores to the 1.0 overlay | One board, volatile PL |

The 1.0 targets are unchanged. Their lock entries and profile bytes equal the previous commit's, and all 34 + 34 source hashes still verify against `78ac5da`.

## Affected modules and migration plan

| Module | Change needed before `ACTIVE` | Rows |
| --- | --- | --- |
| FaultSim | Zmmul ops; sequencer and stream MMIO; reject 1.0-only MMIO on 2.0; differential tests against 2.0 RTL | SIM rows, INT01 |
| FaultSDK | `-march=rv32i_zmmul`, fw2 `link.ld`/`crt0.S`, word-list images (imem/dmem/scratch hex), AXI loader bundle | SDK07, SDK08 |
| FaultNN | Numeric contract checks against `oracle.py`: epoch, stride and tie rules | NN06 |
| FaultCC | 2.0 backends (full/reuse/cert/joint/adaptive) emitting fv2 firmware with certificate metadata | CC08 |
| FaultOS | HAL that uses only the declared 2.0 MMIO; DMA and UART paths disabled on 2.0 | OS03 |
| FaultDebug | PL counters (CYCLE, OUT_CRC, SEQ_BUSY_CYCLES); no physical single-step | DBG05 |
| FaultLab | Claims and receipts that cite this target's id and hash; G10 frozen run | LAB04, LAB06, LAB09–LAB11, INT05 |
| Studio | Show the target identity; block 2.0 actions until `ACTIVE` | UI04 |

Board runs on this target follow the manifest's scope: the owner runs them on 192.168.2.99 and returns raw receipts, and each run needs the owner's separate approval. The archived K4 board receipts used this same bit/HWH, built from hardware commit `6ac09b8`, an ancestor of `f7272017`.
