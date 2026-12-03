#include "common.inc"
.section .text.start,"ax",@progbits
    .globl _start
_start:
    li t0, 0x20000100
    li t1, 85
    sw t1, 0(t0)
    pass
#include "fail.inc"
