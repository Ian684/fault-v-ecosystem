.section .text.init,"ax",@progbits
.globl init_data
init_data:
    la t0, __data_start
    li t1, 0x10000190
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x00000008
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x00000001
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x00000007
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x1000006c
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x00000008
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x00000002
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x00000002
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x00000001
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x00000002
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x00000001
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x00000003
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x10000074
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
    li t1, 0x00000002
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x00000001
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x000000ff
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x00000003
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x00000001
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0xffffffff
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x7fffffff
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x80000000
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x00000001
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0xfffffffe
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x0000ff02
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x0301ff02
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x01fe02ff
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x07f805fd
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x01010101
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x01010101
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x04030201
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x0403feff
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x02020100
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x03030303
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x04040404
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x04040404
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x05050505
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x05050505
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x05050505
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x05050505
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x06060606
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x06060606
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x06060606
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x06060606
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x06060606
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x06060606
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x06060606
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x06060606
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x07070707
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x07070707
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x07070707
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x07070707
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x07070707
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x07070707
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x07070707
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x07070707
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x07070707
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x07070707
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x07070707
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x07070707
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x07070707
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x07070707
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x07070707
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x07070707
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x08080808
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x08080808
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x08080808
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x08080808
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x08080808
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x08080808
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x08080808
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x08080808
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x08080808
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x08080808
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x08080808
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x08080808
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x08080808
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x08080808
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x08080808
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x08080808
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x08080808
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x08080808
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x08080808
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x08080808
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x08080808
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x08080808
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x08080808
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x08080808
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x08080808
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x08080808
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x08080808
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x08080808
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x08080808
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x08080808
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x08080808
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x08080808
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x00000000
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x00000000
    sw t1, 0(t0)
    addi t0, t0, 4
    ret
