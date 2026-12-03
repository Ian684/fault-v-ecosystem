# ADR 0005 — Scalar arithmetic and RV32I runtime

FaultNN widens sums, saturates once to INT32 and applies the pinned Fault-V 1.0 RQNT8 rule for quantized outputs. This gives the host and target the same defined result at the INT32 bounds. The streaming path keeps caller-owned signed INT8 frames and computes the complete causal frame output. Workspace size is taps × input channels.

For portable 64-bit arithmetic, use the toolchain's RV32I/ILP32 compiler runtime. The reference implementation and the independent Python oracle keep separate rounding code. SDK builds link with the compiler runtime only when requested. The linker discards exception unwind frames for this freestanding application, and the firmware packager accepts constant-only initialized data in the ordinary DMEM region. ELF segment mapping, startup memory bounds and instruction checks still apply.

The host evidence covers signed INT8 operations, causal and valid padding, alias rejection, negative ties and streaming wrap. The pinned ASIC RTL run verifies functional output, repeated UART boot, CRC rejection and architectural stack writes at a simulation-only UART divisor. The ordinary ASIC DMA example was rerun with the default UART divisor. Accelerator selection, cycle benchmarking and physical deployment remain separate acceptance items.
