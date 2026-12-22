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
    li t1, 0x10000120
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x100000e0
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x00000200
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x00000010
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x00194382
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x00000000
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x100023c0
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x100023a0
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x00000008
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x00000008
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x0016479a
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x00000000
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x100021a0
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x10002160
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x00000020
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x00000010
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x001545d7
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x00000000
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x10010000
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x10002120
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x00000040
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x00000010
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x00164d81
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x00000000
    sw t1, 0(t0)
    addi t0, t0, 4
    ret
