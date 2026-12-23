#include "mmio.h"

static volatile unsigned source[] = {0x01020304u, 0xff01fe02u, 0x12345678u, 0x80000001u};
static volatile unsigned ran;
#define DEST ((volatile unsigned *)SCRATCH_BASE)

static unsigned wait_done(void)
{
    for (unsigned n = 0; n < 1024; n++) {
        unsigned status = REG32(DMA_BASE + JOB_STATUS);
        if (status & JOB_DONE)
            return status;
    }
    return ~0u;
}

int main(void)
{
    if (ran || source[0] != 0x01020304u || source[3] != 0x80000001u)
        return 2;
    REG32(DMA_BASE + JOB_SRC_A) = (unsigned)source;
    REG32(DMA_BASE + JOB_DST) = (unsigned)source;
    REG32(DMA_BASE + JOB_COUNT) = 4;
    REG32(DMA_BASE + JOB_CONTROL) = JOB_START;
    if (wait_done() != (JOB_OVERLAP_STATUS | JOB_DONE | JOB_ERROR)
            || REG32(DMA_BASE + JOB_PROGRESS))
        return 2;
    REG32(DMA_BASE + JOB_CONTROL) = JOB_CLEAR;
    if (REG32(DMA_BASE + JOB_STATUS))
        return 2;

    REG32(DMA_BASE + JOB_DST) = (unsigned)DEST;
    REG32(DMA_BASE + JOB_CONTROL) = JOB_START;
    if (wait_done() != JOB_DONE || REG32(DMA_BASE + JOB_PROGRESS) != 4)
        return 2;
    for (unsigned i = 0; i < 4; i++) {
        if (DEST[i] != source[i])
            return 2;
    }
    volatile unsigned stack_result;
    unsigned dot, a = DEST[0], b = DEST[1];
    __asm__ (".insn r 0x0b, 0, 0, %0, %1, %2"
             : "=r"(dot) : "r"(a), "r"(b));
    stack_result = dot;
    if (stack_result != 3)
        return 2;

    /* The next UART boot must restore both .data and .bss. */
    source[0] = 0;
    ran = 1;
    REG32(GPIO_OUT) = 5;
    REG32(UART_DATA) = 'D';
    return 1;
}
