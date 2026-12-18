.text
startcode:
.word 0x05500093
.word 0x34009173
.word 0x3400a1f3
.word 0x3400b273
.word 0x3400d373
.word 0x3400e3f3
.word 0x3400f473
.word 0x34002473
.word 0x00100073
.org 0x1000
.globl _start
_start:
  la x31,hang
  csrw mtvec,x31
  j startcode
hang: j hang
