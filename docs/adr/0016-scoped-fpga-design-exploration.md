# ADR 0016 · Scoped FPGA design exploration

Status is accepted for local tooling as of 2026-12-04.

Use PicoRV32's pinned upstream parameters for three executable Vivado synthesis candidates. The shared scope is an out-of-context core on `xc7z020clg400-1`, with a 20 ns constraint and no external RAM or peripherals. The objectives are lower LUT count and higher setup slack. Nonnegative setup slack is a hard limit. The core setup slack is a synthesis estimate. Board, routed, ASIC and estimated power evidence stay separate.

Dry run is the default. Actual synthesis requires `--run` and an explicit Vivado directory. The cache key binds configuration, source, executable, version, script, Python and timeout identities. Successful cache hits recheck the source receipt and raw logs. An earlier 1 s timeout stayed in the Vivado child for 34.94 s. The process tree now terminates on timeout, with two repeat runs taking 1.17 s and 1.16 s. Each retained its own failed receipt and produced no frontier point.

The incremental Pareto implementation agrees with an independent all-pairs oracle on 144 tables. The fixture tables test the tool. The three FPGA measurements come from actual Vivado runs. FaultStudio reads and verifies the pinned batch and displays the same frontier.

[First timeout receipt](../../evidence/k5-sweep-20261204T115240Z-4642682c/receipt.json) · [Independent validation](../../evidence/k5-sweep-validation-20261204T115706Z-3fc48091/receipt.json)
