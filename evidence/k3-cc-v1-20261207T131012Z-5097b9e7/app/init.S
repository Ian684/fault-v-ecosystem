.section .text.init,"ax",@progbits
.globl init_data
init_data:
    la t0, __data_start
    li t1, 0x00000000
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x00000000
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x00000000
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x00000000
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x00000000
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x00000000
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x00000000
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x00000000
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x00000018
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x00000002
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x0000000e
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x00000036
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x0000003e
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x00000006
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x000000a4
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x00000002
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x00000000
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x00000002
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x00000000
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x00000002
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x00000004
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x00000002
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x00000002
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x00000000
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x00000000
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x93e4042f
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0xfdff0301
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x01fd0102
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x000201ff
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x01010004
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x00000001
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x00000100
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x00ff0000
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0xff000000
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x00000000
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x00000000
    sw t1, 0(t0)
    addi t0, t0, 4
    ret
