#include "common.inc"
.section .text.start,"ax",@progbits
.globl _start
_start:
    li t0, 0x10000000
    li t1, 0x5a5a
    sw t1, 0(t0)
    fence rw,rw
    lw t2, 0(t0)
    bne t1,t2,fail
    finish 70
#include "fail.inc"
