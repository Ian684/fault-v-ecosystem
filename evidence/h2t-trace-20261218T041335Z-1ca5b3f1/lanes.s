.text
startcode:
.word 0x110000b7
.word 0xff100113
.word 0x0000a023
.word 0x00209123
.word 0x00209183
.word 0x0020d203
.word 0x002080a3
.word 0x0010c283
.word 0x0000a303
.word 0x00100073
.org 0x1000
.globl _start
_start:
  la x31,hang
  csrw mtvec,x31
  j startcode
hang: j hang
