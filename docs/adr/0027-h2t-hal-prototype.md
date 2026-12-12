# ADR 0027: H2T SDK HAL prototype

Status: Implemented for functional simulation (2026-12-12).

The prototype follows the H2T v0.2.2 draft at hardware Git object
`3b8adbd651f27814bcfad0301a6ee118a0fb2982:v2/spec/h2t_arch.md`. H2T RTL is pending.

Link `crt0_h2t.S` and `h2t_hal.c` with the existing SDK memory layout and compile for
`rv32im_zicsr/ilp32` with `-msmall-data-limit=0 -mno-relax`. The loader places initialized data
directly in DMEM. Startup zeros BSS and installs a direct `mtvec`. The default retains the reset
value of `mfvhalt` and halts at the final `ebreak`. Define `H2T_ENABLE_TRAPS` to clear that bit after
installing the vector.

Trap entry saves the caller-saved integer registers. Application hooks receive MSI, MTI, MEI and
synchronous exceptions. Hooks run with interrupts masked. For trusted U-mode code, configure PMP
for the code and shared stack before calling `h2t_enter_user`. A U-mode syscall puts its number in
`a7` and its argument in `a0`. The M-mode hook supplies the return value in `a0`, and execution
resumes after the `ecall` in U-mode. The startup stack is shared with the trap handler.

`tests/test_h2t_hal.py` compiles six firmware cases and loads their linked IMEM and DMEM words into
`H2TMachine`. Draft sections 3.1, 4, 5, 6 and 7 supply the architecture expectations. SDK08 retains
its existing board evidence scope.
