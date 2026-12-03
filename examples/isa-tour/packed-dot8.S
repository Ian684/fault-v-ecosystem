#include "common.inc"
.section .text.start,"ax",@progbits
    .globl _start
_start:
    li t0, 0x11111111
    li t1, 0x22222222
    .insn r 0x0b, 6, 1, t2, t0, t1
    li t3, 16
    bne t2, t3, fail
    finish 56
#include "fail.inc"
