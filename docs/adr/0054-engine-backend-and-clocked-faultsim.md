# ADR 0054: DOT4-engine backend for Fault-V 1.0, and FaultSim with a clock

Date: 2026-12-23. Status: accepted. No acceptance row changes its status.

## Context

Fault-V 1.0 has a streaming DOT4 engine that reads SRAM by itself, but no compiled network used it. The `packed` backend runs DOT4 on the CPU, and the speech network needs 5.2 s at 25 MHz for a window of 0.512 s. FaultSim gave no time for programs that start jobs, so faster firmware could only be judged with long RTL runs.

## Decision

- `fv cc compile --backend engine` sums each filter with one engine job (`fault_nn_v1.c`). The CPU finishes a filter while the engine sums the next one. The ring buffers hold their frames twice, so a window is always one aligned block. Shapes that the engine cannot take, and jobs that it refuses, run on the CPU.
- The firmware reads the lab input with the same protocol and CRC, but takes the eight bits of a byte without a loop.
- `fv cc run` runs a compiled package and shows the answer, the cycles and the share of every function.
- `v1_timed.py` gives FaultSim a clock: one SRAM port for the CPU, the DMA and the DOT4 engine with round-robin grants, a busy engine for as long as on the chip, and UART back-pressure. The rules come from the RTL source. `v1_cycles.py` and the package lists of ADR 0034 are unchanged.
- The boot loader clears the unused instruction memory. FaultSim now does the same: a program that runs past its image stops with cause 1, as on the chip, not with cause 3.

The other backends produce the same bytes as before.

## Result

Cycles between GPIO 1 and GPIO 2 on the pinned RTL, for one window with its lab input. The network share is the part outside the input functions, from FaultSim.

| Network | Before | Engine | Network share before | Network share now |
| --- | ---: | ---: | ---: | ---: |
| `kws10_primary_flat` | 130,766,632 (packed) | 8,118,907 | 119,460,598 | 4,703,867 |
| `kws10_gap` | 129,227,304 (packed) | 8,116,603 | 117,921,270 | 4,701,563 |
| `pu3_flat` | 12,953,209 (packed) | 1,094,151 | 11,539,987 | 642,823 |
| `pu3_gap` | 72,561,202 (scalar) | 1,102,539 | 71,147,980 | 651,211 |

At 25 MHz the speech window of 0.512 s now takes 0.325 s, input included.

## Checks

| Check | Evidence |
| --- | --- |
| The four networks on the RTL, two boots each: cycle and value of every retirement, answers equal to the independent reference | `v1-timed-rtl-20261222T222454Z-73c72555` |
| 120 random programs with CPU, DMA, engine, UART and GPIO at once: all equal in every retirement. 12 errors planted in the model: each one is noticed | `v1-timed-rtl-20261222T222713Z-e5471a42` |
| 85 archived RTL logs, 158,574,806 retirements, among them the four older network runs: same number of retirements, cycles between marks, UART bytes and engine requests, and the same cycle for each of the 174,428 retirements that the logs list | `v1-timed-audit-20261222T222943Z-c0f9d5a3` |
| Random networks for all backends against references that share no code with the compiler, with planted faults | `fuzz-compiler-20261222T222943Z-96b6d703` |
| The kernels against the portable ones on the host with sanitizers, 12 planted faults | `tests/test_nn_v1.py` |
| Slow, silent and wrong lab input on the archived package | `tests/test_cc_engine.py` |

## Limits

- Simulation only. No engine package has run on a board.
- The lab in these runs answers at once. Each further look at the pins costs about 28 cycles, and a byte allows 2,046 of them before the firmware reports an error.
- A network owns the DOT4 engine while it runs.
- The doubled ring buffers need more scratch memory. A network whose buffers do not fit is refused, and so are `--stream-head` and a pooling head over more than 258 frames.
- `fv cc run` and `fv sim run --cycles accurate` call the time of any other package `estimated`, although the rules are the same.
