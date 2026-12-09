.section .text.init,"ax",@progbits
.globl init_data
init_data:
    la t0, __data_start
    li t1, 0x00164c94
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x00000000
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x00000020
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x000000a0
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x00000160
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x10002e60
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x10002e20
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x00000001
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x00000010
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x00000020
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x00000008
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x00174ade
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x10010000
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x10002dc0
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x00000010
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x00000018
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x00000008
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x00000004
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x00176a9b
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x100021c0
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x10002180
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x00000018
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x00000010
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x00000008
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x00000008
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x001549d0
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x00000000
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x00000000
    sw t1, 0(t0)
    addi t0, t0, 4
    ret
