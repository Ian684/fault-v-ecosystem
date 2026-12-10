# 0 "init.S"
# 0 "<built-in>"
# 0 "<command-line>"
# 1 "init.S"
.section .text.init,"ax",@progbits
.globl init_data
init_data:
    la t0, __data_start
    li t1, 0x04030201
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x0403feff
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x00000000
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x00000000
    sw t1, 0(t0)
    addi t0, t0, 4
    ret
