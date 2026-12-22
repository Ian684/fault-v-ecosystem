# ADR 0049: random tests for FaultCC and FaultSim, and a scan of the eight packages

Date: 2026-12-22. Status: accepted. No acceptance row changes.

## Context

FaultCC was checked on a fixed set of models, and FaultSim against Spike with one fixed seed per core. Fixed tests keep passing while other inputs fail. The owner also asked for one scan of all eight packages with improvements (「弄完掃一次八大環境，優化一下」).

## Decision

1. `tests/fuzz_compiler.py` compiles random ONNX classifier heads and random causal INT8 Conv1D networks. References that share no code with the compiler judge every output: the ONNX operator formulas in numpy, and `packages/fault-lab/int8_reference.py`. Every model runs on the host with sanitizers. A part of them also runs as v1 firmware in FaultSim.
2. `tests/fuzz_simulator.py` runs the program generators of `run_spike.py` and `run_h2t_spike.py` with many seeds and compares every retired instruction with the pinned Spike.
3. Both scripts then put ten known faults into copies of the code. A run fails unless each fault is noticed.
4. `tests/test_cli_malformed.py` gives damaged files to the CLI commands. Each command has to end with exit 1 and one line that says what is wrong.
5. The scan read all eight packages and `fv.py`. Defects with a concrete failing input were fixed and got a test. The rest is listed under "Left as it is".

## Result

- Compiler: 1,280 models, 11,520 output comparisons, no mismatch (`fuzz-compiler-20261222T083616Z-bb6912b4`, `fuzz-compiler-20261222T092951Z-76fb6e76`).
- Simulator: 5,855,533 retired instructions equal to Spike, for RV32I and for the H2T core with traps, user mode and PMP (`fuzz-simulator-20261222T092754Z-67ae2142`).
- Failed development runs are kept, each with a `NOTE.txt`.

| Found | Fixed in |
|---|---|
| Some networks lowered with `cc lower --stream-head` did not link as firmware, because GCC turned `= {0}` into a call to `memset`. The path that ran the frozen networks in RTL (weights and scratch from outside) already used a loop. | `packages/fault-cc/native.py` |
| Hex words over 32 bits in `--input` or `--expected` were cut to fit, or ended in a traceback. | `fv.py` |
| `contract inspect` refused both active 2.0 targets. | `fv.py` |
| `v2 sim` and `v2 debug` on a compiled model printed only `'dmem_base'`. They now say that FaultSim does not model the sequencer. | `fv.py` |
| Damaged JSON files ended several commands in a traceback or a bare key name. | `fv.py` |
| FaultStudio showed "cannot run" for a program that faults or never ends, and hid the compiler's error message. | `packages/fault-studio` |
| Cancelling a 2.0 build during its board-bundle steps was reported as a failed build. | `packages/fault-studio/compiler.py` |

FaultSim is about 1.5 times faster with an identical trace (1,220,437 instructions). Repeated code in `fv.py`, `serve.py` and `compiler.py` was merged. The package READMEs no longer describe finished work as open.

## Left as it is

- `packages/fault-sdk/v2_board_run.py` ends with a bare `KeyError` when a manifest has no `results`. The release check accepts only the owner-approved hash of this file, so the fix waits for the next approved revision. The host tools always write that field.
- The vendored files in `v2_bound` and `v2_bound_h2t` belong to the hardware project and were not reviewed.
- One-off audit scripts in `packages/fault-lab` stay, because the receipts they wrote are cited.

## Limits

- The generated networks stay inside the shapes that the importers accept. No RTL ran.
- FaultSim is a functional model. The speed figure is host time on one computer.

## Reproduction

```powershell
wsl -d Ubuntu-D -u anton --cd /mnt/e/Codex/fault-v-ecosystem --exec python3 -B tests/fuzz_simulator.py
wsl -d Ubuntu-D -u anton --cd /mnt/e/Codex/fault-v-ecosystem --exec python3 -B tests/fuzz_compiler.py --seed 7
```

The first takes about one minute, the second about two.
