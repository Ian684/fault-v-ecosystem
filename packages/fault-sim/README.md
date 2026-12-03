# fault-sim

FaultSim runs pinned ASIC firmware packages with the independent RV32I and Fault-V 1.0 custom CPU model, initialized SRAM access rules, functional DMA and streaming DOT4 jobs. Use `python -B fv.py sim run example.fvp --target fv1-asic-core --trace example.jsonl` and use `sim replay` with the same package and trace to detect differences.

The CLI reports `timing.model = functional` and `timing.cycles = null`. Retirements count architectural commits. DMA and DOT4 finish on a functional status read. Functional jobs do not provide a cycle model of bus arbitration or the UART. Consult the matched RTL cycle measurements for measured workloads. [Performance and scope](../../docs/baseline/SIM_PERFORMANCE.md)
