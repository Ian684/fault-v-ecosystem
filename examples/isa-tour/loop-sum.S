#include "common.inc"
.section .text.start,"ax",@progbits
    .globl _start
_start:
    li a0, 10
    li a1, 0
1:
    add a1, a1, a0
    addi a0, a0, -1
    bne a0, zero, 1b
    li t0, 55
    bne a1, t0, fail
    finish 76
#include "fail.inc"
