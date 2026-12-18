/* H2T-1 simulation only. Each 128-byte frame holds mepc, x1..x31. */
.option norvc
.section .data
.macro frame entry, id
    .word \entry
    .set regno, 1
    .rept 31
        .if regno == 2
            .word 0x10004000 - 1024*\id
        .else
            .word 256*(\id+1)+regno
        .endif
        .set regno, regno+1
    .endr
.endm
frame sum, 0
frame squares, 1
frame hash, 2
ticks: .word 0
results: .word 0,0,0

.section .text
.global _start
_start:
    la t0, trap
    csrw mtvec, t0
    csrci 0x7c0, 1
    li t0, 0x02004000
    li t1, 3072
    sw t1, 0(t0)        /* high word resets to zero, bounded run */
    li t0, 128
    csrw mie, t0
    li t0, 128
    csrs mstatus, t0    /* MPIE for first mret */
    li sp, 0x10000000
    j restore

trap:
    csrrw sp, mscratch, sp
    sw x1, 4(sp)
    .irp n,3,4,5,6,7,8,9,10,11,12,13,14,15,16,17,18,19,20,21,22,23,24,25,26,27,28,29,30,31
        sw x\n, 4*\n(sp)
    .endr
    csrr t0, mscratch
    sw t0, 8(sp)
    csrr t0, mepc
    sw t0, 0(sp)
    csrr t0, mcause
    li t1, 0x80000007
    bne t0, t1, fail
    la t0, ticks
    lw t1, 0(t0)
    addi t1, t1, 1
    sw t1, 0(t0)
    li t2, 12
    beq t1, t2, finish
    li t2, 0x02004000
    lw t3, 0(t2)
    li t4, 3072
    add t3, t3, t4
    sw t3, 0(t2)
    addi sp, sp, 128
    bne sp, t0, restore
    li sp, 0x10000000
restore:
    csrw mscratch, sp
    lw t0, 0(sp)
    csrw mepc, t0
    lw x1, 4(sp)
    .irp n,3,4,5,6,7,8,9,10,11,12,13,14,15,16,17,18,19,20,21,22,23,24,25,26,27,28,29,30,31
        lw x\n, 4*\n(sp)
    .endr
    lw sp, 8(sp)
#ifdef CORRUPT
    addi s11, s11, 1
#endif
    mret
fail:
    csrsi 0x7c0, 1
    .word 0
finish:
    csrsi 0x7c0, 1
    ebreak

/* No system instructions, calls or yields. Keep computing after publishing. */
.macro task name, offset
\name:
    li a0, 180
    li s11, 0
1:
    .if \offset == 0
        add s11, s11, a0
    .elseif \offset == 4
        mul a1, a0, a0
        add s11, s11, a1
    .else
        slli a1, s11, 5
        add s11, s11, a1
        xor s11, s11, a0
    .endif
    addi a0, a0, -1
    bnez a0, 1b
    la a2, results
    sw s11, \offset(a2)
2:
    addi a3, a3, 1
    j 2b
.endm
task sum, 0
task squares, 4
task hash, 8
