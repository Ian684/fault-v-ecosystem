#include "common.inc"
.section .text.start,"ax",@progbits
.globl _start
_start:
    li a0, 0x10000000
    li t0, 0x01020304
    sw t0, 0(a0)
    li t0, -1
    sw t0, 4(a0)
    li t0, 0xff01fe02
    sw t0, 8(a0)
    li t0, 0x02020202
    sw t0, 12(a0)
    li a1, 0x10010000
    li t0, 0x20000400
    sw a0, 8(t0)
    addi t1, a0, 8
    sw t1, 12(t0)
    sw a1, 16(t0)
    li t1, 2
    sw t1, 20(t0)
    li t1, 1
    sw t1, 0(t0)
    li t2, 256
1:
    lw t1, 4(t0)
    andi t3, t1, 2
    bne t3, zero, 2f
    addi t2, t2, -1
    bne t2, zero, 1b
    j fail
2:
    li t3, 2
    bne t1, t3, fail
    lw t1, 24(t0)
    bne t1, t3, fail
    lw t1, 0(a1)
    li t3, -5
    bne t1, t3, fail
    finish 65
#include "fail.inc"
