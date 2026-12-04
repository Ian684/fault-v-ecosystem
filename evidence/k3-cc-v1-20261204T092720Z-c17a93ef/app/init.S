.section .text.init,"ax",@progbits
.globl init_data
init_data:
    la t0, __data_start
    li t1, 0x0000007f
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0xffffff80
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x00000040
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0xffffffc0
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0xffffff7e
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0xffffff81
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x000001fc
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x00000002
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0xff01807f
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
    li t1, 0x0000007f
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x00007f00
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x007f0000
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x7f000000
    sw t1, 0(t0)
    addi t0, t0, 4
    ret
