# fault-sim

For opt-in v1 ASIC timing, run `python -B fv.py sim run evidence/k3-cc-v1-20261207T131012Z-5097b9e7/app/firmware.fvp --target fv1-asic-core --max-steps 20000 --cycles accurate`. Replay accepts the same option. The count starts on first accepted fetch and ends on last retirement, including both edges. Only the five [O01 packages](../../docs/adr/0030-v1-retirement-cycles.md) report accurate timing. Other packages report estimated timing or reject unsupported IO. Trace replay checks architecture only.

FaultSim runs pinned ASIC firmware packages with the independent RV32I and Fault-V 1.0 custom CPU model, initialized SRAM access rules, functional DMA and streaming DOT4 jobs. Use `python -B fv.py sim run example.fvp --target fv1-asic-core --trace example.jsonl` and use `sim replay` with the same package and trace to detect differences.

By default the CLI reports `timing.model = functional` and `timing.cycles = null`. Retirements count architectural commits. DMA and DOT4 jobs finish on a functional status read. Functional jobs do not provide a cycle model of bus arbitration or the UART. Consult the matched RTL cycle measurements for measured workloads. [Performance and scope](../../docs/baseline/SIM_PERFORMANCE.md)
