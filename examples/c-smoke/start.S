    .section .text.start,"ax",@progbits
    .globl _start
_start:
    li a0, 5
    li a1, -3
    jal ra, calculate
    ebreak
