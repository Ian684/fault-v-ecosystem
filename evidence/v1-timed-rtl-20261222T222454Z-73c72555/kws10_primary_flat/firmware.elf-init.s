# 0 "init.S"
# 0 "<built-in>"
# 0 "<command-line>"
# 1 "init.S"
.section .text.init,"ax",@progbits
.globl init_data
init_data:
    la t0, __data_start
    li t1, 0x00000000
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x1db71064
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x3b6e20c8
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x26d930ac
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x76dc4190
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x6b6b51f4
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x4db26158
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x5005713c
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0xedb88320
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0xf00f9344
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0xd6d6a3e8
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0xcb61b38c
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x9b64c2b0
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x86d3d2d4
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0xa00ae278
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0xbdbdf21c
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x100001ac
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x1000016c
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x00000200
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x00000010
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x00164c94
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x00000000
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x10002e8c
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x10002e4c
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x00000020
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x00000010
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x00174ade
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x00000000
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x10010000
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x10002dec
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x00000080
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x00000018
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x00176a9b
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x00000000
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x100021ec
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x100021ac
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x000000c0
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x00000010
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x001549d0
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x00000000
    sw t1, 0(t0)
    addi t0, t0, 4
    ret
