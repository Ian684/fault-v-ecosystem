.text
startcode:
.word 0xffd00093
.word 0x00700113
.word 0x022081b3
.word 0x0030c233
.word 0x4011d293
.word 0xfff10113
.word 0xfe011ee3
.word 0x00010463
.word 0xffffffff
.word 0x00100073
.org 0x1000
.globl _start
_start:
  la x31,hang
  csrw mtvec,x31
  j startcode
hang: j hang
