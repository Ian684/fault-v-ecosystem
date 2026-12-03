#include "common.inc"
.section .text.start,"ax",@progbits
    .globl _start
_start:
    li t0, 0x10000000
    li t1, 0x10010000
    li t2, 0xfedcba98
    sw t2, 0(t0)
    lw t3, 0(t0)
    sw t3, 0(t1)
    lbu t3, 3(t1)
    li t2, 254
    bne t3, t2, fail
    finish 83
#include "fail.inc"
