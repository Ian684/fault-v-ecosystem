.macro pass
    li t0, 0x20000000
    li t1, 1
    sw t1, 0(t0)
    ebreak
.endm
.macro finish byte
    li t0, 0x20000100
    li t1, \byte
    sw t1, 0(t0)
    pass
.endm
