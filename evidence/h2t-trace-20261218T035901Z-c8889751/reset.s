.text
startcode:
.word 0x34402573
.word 0x301025f3
.word 0x00100073
.org 0x1000
.globl _start
_start:
  la x31,hang
  csrw mtvec,x31
  j startcode
hang: j hang
