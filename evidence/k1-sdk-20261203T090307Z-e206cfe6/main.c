unsigned calculate(unsigned a, unsigned b)
{
    unsigned dot;
    __asm__ (".insn r 0x0b, 0, 0, %0, %1, %2"
             : "=r"(dot) : "r"(a), "r"(b));
    return dot + 69u;
}
