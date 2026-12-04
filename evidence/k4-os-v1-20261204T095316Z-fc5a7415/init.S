.section .text.init,"ax",@progbits
.globl init_data
init_data:
    la t0, __data_start
    ret
