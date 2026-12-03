# ADR 0008 — Compare ASIC programs from UART load to halt

Validate each seeded executable through the UART pins of the pinned v1 ASIC top. Initialize every SRAM location the program reads and check chosen values with a separate arithmetic oracle. Compare CPU retirement fields, terminal fault and I/O, and DMA/DOT4 requests in order within each engine. Disjoint and conflicting job pairs share the same test infrastructure.

Compare only values after bounded settling for operations whose progress depends on cycles. The functional simulator completes a job when software reads its status. The RTL arbitration timeline is separate. Preserve raw RTL and functional traces with each run, including failures, and report measured performance from the separately instrumented RTL runs.
