#include "common.inc"
.section .text.start,"ax",@progbits
    .globl _start
_start:
    li t0, 0x20000200
    li t1, 5
    sw t1, 0(t0)
    lw t2, 0(t0)
    bne t1, t2, fail
    finish 71
#include "fail.inc"
