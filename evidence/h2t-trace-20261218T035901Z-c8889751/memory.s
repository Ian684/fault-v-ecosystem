.text
startcode:
.word 0x110000b7
.word 0x00008093
.word 0x12345137
.word 0x67810113
.word 0x0020a023
.word 0x00208123
.word 0x00208503
.word 0x0000a503
.word 0x00100073
.org 0x1000
.globl _start
_start:
  la x31,hang
  csrw mtvec,x31
  j startcode
hang: j hang
