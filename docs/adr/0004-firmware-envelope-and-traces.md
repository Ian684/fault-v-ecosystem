# ADR 0004 — Firmware envelope, architectural traces and Spike independence

Phase K2 uses a bounded canonical JSON envelope with hex-encoded segment bytes. ELF input must be a static little-endian RV32 executable. The current builder accepts word-aligned .text, .data and .bss with supported permissions and placement, checks PT_LOAD mappings and rejects unresolved relocations and symbols. The manifest binds the hardware commit, target, ABI, contract hash, ELF hash and per-segment hashes. A standalone hash establishes integrity. It does not assert trusted authorship.

Only IMEM bytes go to the UART loader. The DMEM sections describe required startup data and the layout to be exercised by the firmware. Sim starts with undefined SRAM and does not preload these sections. The retained build and execution receipts link the .fvp back to GCC, the ELF and the actual RTL run. General model packaging and additional executable ELF layouts remain separate K2/K3 work.

The functional machine supports stepping and in-memory snapshots. The JSONL replay format identifies the package, contract and target and compares ordered commits and terminal outputs, including observed job transactions. Input corruption reports the first differing record. The v1 job models complete on the first status read and use ownership checks; this is an architectural model with a documented service policy. Cycle claims require timing evidence from RTL or an authorized board.

Spike is a separately built official source dependency. Zicsr serves its reset trampoline. The registered workload's compared interval contains only standard RV32I instructions. For custom operations and Fault-V-specific halt semantics the differential runs against the two pinned RTL profiles, with no use of Spike as a custom oracle.
