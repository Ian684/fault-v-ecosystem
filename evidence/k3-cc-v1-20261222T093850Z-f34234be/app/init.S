.section .text.init,"ax",@progbits
.globl init_data
init_data:
    la t0, __data_start
    li t1, 0x00000012
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0xffffffed
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x00000011
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x00000000
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0xfffff60a
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x0000279a
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0xffffe6b7
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x00000001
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
    li t1, 0x93e4042f
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0xc491d60e
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x78c5db7d
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0xc98f2acb
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x0fffe6e3
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0xfa030405
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x048101e4
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x0605f630
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0xc3f9211e
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x000509cc
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0xf60bf510
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0xf700f7cc
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x1709efea
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x0b090804
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x03100801
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x0c0b09e2
    sw t1, 0(t0)
    addi t0, t0, 4
    ret
