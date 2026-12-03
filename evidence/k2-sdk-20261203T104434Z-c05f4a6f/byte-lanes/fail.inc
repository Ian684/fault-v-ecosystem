fail:
    li t0, 0x20000000
    li t1, 2
    sw t1, 0(t0)
    ebreak
