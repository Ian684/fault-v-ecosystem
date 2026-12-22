.section .text.init,"ax",@progbits
.globl init_data
init_data:
    la t0, __data_start
    li t1, 0x01020304
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0xff01fe02
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0xff01fe02
    sw t1, 0(t0)
    addi t0, t0, 4
    li t1, 0x01020304
    sw t1, 0(t0)
    addi t0, t0, 4
    ret
