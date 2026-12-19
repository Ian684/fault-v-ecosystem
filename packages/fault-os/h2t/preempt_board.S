/* O02 on the board path of fv2-pynq-h2t-k4_62 (ADR 0043): the preemptive round-robin kernel of
   packages/fault-os/h2t1/preempt.S (ADR 0039), reporting through the stream IO instead of a simulator trace, so
   the same image runs on the RTL board bench and on the board.

   Three tasks never yield, call or use system instructions. The CLINT timer (mtimecmp = n * PERIOD, mtime reset
   with the SoC by the board loader) preempts them; the M-mode handler saves the interrupted task's mepc and
   x1..x31 into its 128-byte frame and restores the next task's frame (round robin), 12 ticks in all.

   Output words (stream IO +0x8):
     per tick n = 1..12:  F6000000 | n << 8 | interrupted task (0 sum, 1 squares, 2 hash)
                          the interrupted task's mepc
                          mtime at handler entry minus the deadline (interrupt latency upper bound, cycles)
     at the end:          the three task results, then F6FF0000 | ticks
   Build flags (controls): -DCORRUPT changes s11 on every restore; -DNO_ADVANCE never moves to the next frame. */
.option norvc
#define PERIOD 3072
#define SIO_OUT 0x20002008
#define MTIMECMP 0x02004000
#define MTIME 0x0200bff8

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
    csrci 0x7c0, 1          /* halt-on-trap off: traps go to mtvec */
    li t0, MTIMECMP
    li t1, PERIOD
    sw t1, 0(t0)            /* high word resets to zero */
    li t0, 128
    csrw mie, t0            /* MTIE */
    li t0, 128
    csrs mstatus, t0        /* MPIE for the first mret */
    li sp, 0x10000000
    j restore

trap:
    csrrw sp, mscratch, sp
    sw x1, 4(sp)
    .irp n,3,4,5,6,7,8,9,10,11,12,13,14,15,16,17,18,19,20,21,22,23,24,25,26,27,28,29,30,31
        sw x\n, 4*\n(sp)
    .endr
    li t2, MTIME
    lw t5, 0(t2)            /* mtime at entry (after the saves) */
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
    li t2, MTIMECMP
    lw t3, 0(t2)            /* the deadline that fired */
    li t4, SIO_OUT
    li t6, 0x10000000
    sub t6, sp, t6
    srli t6, t6, 7          /* interrupted task = frame index */
    slli a0, t1, 8
    or a0, a0, t6
    li a1, 0xF6000000
    or a0, a0, a1
    sw a0, 0(t4)
    lw a0, 0(sp)
    sw a0, 0(t4)            /* mepc */
    sub a0, t5, t3
    sw a0, 0(t4)            /* latency */
    li t2, 12
    beq t1, t2, finish
    li t2, MTIMECMP
    li t4, PERIOD
    add t3, t3, t4
    sw t3, 0(t2)
#ifndef NO_ADVANCE
    addi sp, sp, 128
#endif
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
    li t4, SIO_OUT
    li a0, 0xF6EE0000
    sw a0, 0(t4)
    csrsi 0x7c0, 1
    ebreak
finish:
    li t4, SIO_OUT
    la a2, results
    lw a0, 0(a2)
    sw a0, 0(t4)
    lw a0, 4(a2)
    sw a0, 0(t4)
    lw a0, 8(a2)
    sw a0, 0(t4)
    li a0, 0xF6FF0000
    or a0, a0, t1
    sw a0, 0(t4)
    csrsi 0x7c0, 1
    ebreak

/* No system instructions, calls or yields. Keep computing after publishing. */
.macro task name, offset
.global \name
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
.global \name\()_spin
\name\()_spin:
    addi a3, a3, 1
    j \name\()_spin
.endm
task sum, 0
task squares, 4
task hash, 8
task_end:
