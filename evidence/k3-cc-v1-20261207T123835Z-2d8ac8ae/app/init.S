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
    li t1, 0x00000027
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0xffffffd9
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x00000000
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x042f0000
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x02fffe01
    sw t1, 0(t0)
    addi t0, t0, 4
    ret
