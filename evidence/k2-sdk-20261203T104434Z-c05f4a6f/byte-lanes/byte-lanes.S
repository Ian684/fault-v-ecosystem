#include "common.inc"
.section .text.start,"ax",@progbits
    .globl _start
_start:
    li t0, 0x10000000
    li t1, 0x80ff7f01
    sw t1, 0(t0)
    li t1, 0x33
    sb t1, 1(t0)
    lh t2, 2(t0)
    li t1, -32513
    bne t2, t1, fail
    lw t2, 0(t0)
    li t1, 0x80ff3301
    bne t2, t1, fail
    finish 77
#include "fail.inc"
