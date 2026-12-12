    .section .text.start,"ax",@progbits
    .globl _start
_start:
    la sp, __stack_top
    la t0, __bss_start
    la t1, __bss_end
1:  bgeu t0, t1, 2f
    sw zero, 0(t0)
    addi t0, t0, 4
    j 1b
2:  la t0, h2t_trap_entry
    csrw mtvec, t0
#ifdef H2T_ENABLE_TRAPS
    csrci 0x7C0, 1
#endif
    call main
    ebreak
3:  j 3b

    .section .text.h2t_trap_entry,"ax",@progbits
    .balign 4
    .type h2t_trap_entry, @function
h2t_trap_entry:
    # Keep the stack 16-byte aligned. The first eight words are a0-a7.
    addi sp, sp, -64
    sw a0, 0(sp)
    sw a1, 4(sp)
    sw a2, 8(sp)
    sw a3, 12(sp)
    sw a4, 16(sp)
    sw a5, 20(sp)
    sw a6, 24(sp)
    sw a7, 28(sp)
    sw t0, 32(sp)
    sw t1, 36(sp)
    sw t2, 40(sp)
    sw t3, 44(sp)
    sw t4, 48(sp)
    sw t5, 52(sp)
    sw t6, 56(sp)
    sw ra, 60(sp)
    mv a0, sp
    call h2t_trap_dispatch
    lw a0, 0(sp)
    lw a1, 4(sp)
    lw a2, 8(sp)
    lw a3, 12(sp)
    lw a4, 16(sp)
    lw a5, 20(sp)
    lw a6, 24(sp)
    lw a7, 28(sp)
    lw t0, 32(sp)
    lw t1, 36(sp)
    lw t2, 40(sp)
    lw t3, 44(sp)
    lw t4, 48(sp)
    lw t5, 52(sp)
    lw t6, 56(sp)
    lw ra, 60(sp)
    addi sp, sp, 64
    mret
    .size h2t_trap_entry, . - h2t_trap_entry
