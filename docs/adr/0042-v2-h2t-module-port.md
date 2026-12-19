# ADR 0042: modules ported to the staged second 2.0 target fv2-pynq-h2t-k4_62 (RTL)

Date: 2026-12-19. Status: accepted.

## Context

ADR 0041 staged `fv2-pynq-h2t-k4_62` as `APPROVED_STAGED`. As for k4_75 (ADR 0023), the modules must pass on the target's RTL before an owner board session can activate it. Codex was out of quota, so Claude did this port.

## Decision

1. **One runner per module, any locked 2.0 target.** `tests/v2_target.py` selects the target (`--target`, default `fv2-pynq-k4_75`). It checks each target against its own SoC source list. For the second target it fills in `stream` and `counters` from the default manifest: the H2T manifest declares its boot "as fv2-pynq-k4_75" and does not repeat them. Every receipt lists what it inherited. `run_v2_sdk`, `run_v2_nn`, `run_v2_os`, `run_v2_os_seq`, `run_v2_debug` and `run_v2_mutations` take the flag.
2. **Verilator patches are per target and recorded by hash.** For k4_75 the patches are unchanged. For H2T, `fv2_soc.sv` gives `uart_rx` an input default (idle high), which Verilator 5.020 rejects. The default is dropped and the unchanged PL wrapper drives the pin `1'b1`, the value the default stood for (the board has no UART RX pin).
3. **SDK.** `build_v2` accepts the H2T ISA (`rv32im_zicsr`) as a declared superset and still emits `rv32i_zmmul` images; the opcode check still rejects divide, CSR and trap instructions in the image. H2T-only code is not an SDK feature yet.
4. **FaultCC.** The H2T manifest binds a different `fv2c.py` (hardware `80e8693`; four added compile-time rejections). It is vendored byte for byte in `packages/fault-cc/v2_bound_h2t/`. `lower_v2.bound_tools` picks the vendored set whose every file matches the manifest and refuses when none does.
5. **FaultSim.** It models the shared subset; every H2T-only region (CLINT, PLIC, UART, GPIO) is an access fault, never approximated. H2T traps, CSRs and interrupts are covered on RTL and against Spike (ADR 0039, 0040), not in FaultSim.
6. **Debug.** The ACTIVE-only control becomes target-aware: a staged target must refuse without `--allow-staged-target`.

## Evidence on the H2T RTL (hardware `80e8693`, contract `52f4c761…`)

| Module | Receipt | Result |
| --- | --- | --- |
| SDK (build, FaultSim, RTL two boots) | `k7-v2-sdk-20261219T140215Z-5a1977c4` | exit 0 |
| OS (cooperative runtime) | `k7-v2-os-20261219T140311Z-b37be502` | exit 0 |
| NN/CC (bound fv2c + fw2, per-hop exact vs the independent reference) | `k7-v2-nn-20261219T140440Z-b849c0bb` | exit 0 |
| OS sequencer HAL | `k7-v2-os-seq-20261219T140658Z-2acc8373` | exit 0 |
| Debug (FaultSim) | `k7-v2-debug-20261219T140423Z-91b6d9b7` | exit 0 |
| Lab RTL mutations | `k7-v2-mutations-20261219T141351Z-74a216bf` | 9/9 killed |

Kept failures: `k7-v2-sdk-20261219T140143Z-bdf4612b` (Verilator rejected the `uart_rx` default before the patch) and `k7-v2-debug-20261219T140356Z-f6f01edc` (the ACTIVE-only control before it became target-aware).

The default target is unaffected. The same runners rerun on k4_75 all exit 0: `k7-v2-sdk-20261219T140826Z-32e187af`, `k7-v2-os-20261219T140854Z-ebed43c0`, `k7-v2-nn-20261219T141027Z-1291866b`, `k7-v2-os-seq-20261219T141236Z-96584f92`, `k7-v2-debug-20261219T141341Z-d7ddf383`.

## Not done, and activation

- Activation needs an owner-approved board session on this target, as ADR 0024/0025 required for k4_75: the SDK, NN and OS paths on the board, plus a board-receipt audit. The lock stays `APPROVED_STAGED` until then.
- This build already carries the H2T-4 sequencer context registers and the EPOCH ring mask (h2t_arch v0.5.0 §6.2). INT04 (two AI streams with save/restore plus a non-AI task) can be attempted on this target in RTL first.
- The O02 preemptive kernel ran on the H2T-1 core testbench (ADR 0039), not yet through this target's PL wrapper.
