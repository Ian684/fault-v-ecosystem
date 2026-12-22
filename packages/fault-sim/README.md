# fault-sim

For opt-in v1 ASIC timing, run `python -B fv.py sim run evidence/k3-cc-v1-20261207T131012Z-5097b9e7/app/firmware.fvp --target fv1-asic-core --max-steps 20000 --cycles accurate`. Replay accepts the same option. The count starts on first accepted fetch and ends on last retirement, including both edges. Only packages whose every retirement edge matched RTL report accurate timing: the five [O01 packages](../../docs/adr/0030-v1-retirement-cycles.md) and sixteen [held-out ones](../../docs/adr/0034-o01-holdout-scope.md). Other packages report estimated timing or reject unsupported IO. Trace replay checks architecture only.

FaultSim runs pinned ASIC firmware packages with the independent RV32I and Fault-V 1.0 custom CPU model, initialized SRAM access rules, functional DMA and streaming DOT4 jobs. Use `python -B fv.py sim run example.fvp --target fv1-asic-core --trace example.jsonl` and use `sim replay` with the same package and trace to detect differences.

By default the CLI reports `timing.model = functional` and `timing.cycles = null`. Retirements count architectural commits. DMA and DOT4 jobs finish on a functional status read. Functional jobs do not provide a cycle model of bus arbitration or the UART. Consult the matched RTL cycle measurements for measured workloads. [Performance and scope](../../docs/baseline/SIM_PERFORMANCE.md)

| File | What it models |
| --- | --- |
| `core.py`, `custom.py` | RV32I with the twelve custom instructions; Zmmul when the 2.0 target asks for it |
| `bus.py`, `soc.py` | v1 memories, DMA and DOT4 jobs, GPIO, UART |
| `soc_v2.py` | 2.0 memories and stream I/O for user firmware (`fv v2 sim`); the sequencer's addresses fault |
| `seq_v2.py` | the 2.0 sequencer and its dot engine for compiled models (`fv v2 sim` on an image from `fv v2 compile`): same words and error causes as the RTL, no cycles |
| `h2t.py` | the trap-capable H2T core: M and U mode, CSRs, PMP, timer and interrupts ([scope](../../docs/adr/0026-h2t-functional-model.md)) |
| `v1_cycles.py` | the retirement-edge timing used by `--cycles accurate` |

A run ends with a halt cause: 1 illegal instruction, 2 misaligned jump target, 3 jump outside the program, 4 and 5 misaligned load and store, 6 and 7 load and store access fault, 8 `ecall`, 9 `ebreak`. `sim run` exits 0 only for the last two.

`tests/fuzz_simulator.py` compares random programs with the pinned Spike, for the v1 core and for H2T. `tests/fuzz_v2_bound.py` repeats every recorded RTL run of a compiled 2.0 model with `seq_v2.py`; all output words must be equal.
