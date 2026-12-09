# 0 "start.S"
# 0 "<built-in>"
# 0 "<command-line>"
# 1 "start.S"
    .section .text.start,"ax",@progbits
    .globl _start
    .globl halt
_start:
    la sp, __stack_top
    jal ra, init_data
    la t0, __bss_start
    la t1, __bss_end
1:
    beq t0, t1, 2f
    sw zero, 0(t0)
    addi t0, t0, 4
    j 1b
2:
    jal ra, main
    li t0, 0x20000000
    sw a0, 0(t0)
halt:
    ebreak
