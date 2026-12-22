int main(void)
{
    *(volatile unsigned *)0x30000000u = 1u;
    return 1;
}
