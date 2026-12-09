.section .text.init,"ax",@progbits
.globl init_data
init_data:
    la t0, __data_start
    li t1, 0x0018537a
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x00000000
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x00000008
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x00000028
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x00000068
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x10000494
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x10000474
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x00000001
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x00000008
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x00000008
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x00000004
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x0017519b
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x10000274
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x10000234
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x00000008
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x00000010
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x00000004
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x00000004
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x001753e7
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x10010000
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x100001f4
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x00000010
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x00000010
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x00000004
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x00000002
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x00165be3
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x00000000
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x00000000
    sw t1, 0(t0)
    addi t0, t0, 4
    ret
