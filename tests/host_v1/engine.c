/* The DOT4 streaming engine for host tests. A job starts at the register access that follows the write of CONTROL,
 * stays busy for `host_polls` status reads, and spoils its result word until it is done. Operands must be static
 * objects: a 32-bit register holds the lower half of their address. */
#include <stdlib.h>
#include "mmio.h"

static volatile unsigned registers[8];
static unsigned remaining;
static int occupied;
unsigned host_jobs, host_polls, host_refuse;

static void *operand(unsigned offset)
{
    volatile uintptr_t near = (uintptr_t)registers;     /* volatile: the sanitizer must not tie the result to it */
    return (void *)(near + (uintptr_t)(intptr_t)(int32_t)(registers[offset / 4] - (unsigned)near));
}

static void complete(void)
{
    const int8_t *left = operand(JOB_SRC_A), *right = operand(JOB_SRC_B);
    int32_t sum = 0;
    for (unsigned lane = 0; lane < 4 * registers[JOB_COUNT / 4]; ++lane)
        sum += left[lane] * right[lane];
    *(volatile int32_t *)operand(JOB_DST) = sum;
    registers[JOB_STATUS / 4] = JOB_DONE;
}

volatile unsigned *host_engine(unsigned address)
{
    volatile unsigned *status = registers + JOB_STATUS / 4;
    if (registers[JOB_CONTROL / 4] == JOB_START) {
        unsigned count = registers[JOB_COUNT / 4];
        registers[JOB_CONTROL / 4] = 0;
        if (++host_jobs == host_refuse || count - 1 >= 1024
                || (registers[JOB_SRC_A / 4] | registers[JOB_SRC_B / 4] | registers[JOB_DST / 4]) & 3) {
            *status = JOB_DONE | JOB_ERROR | 3 << 8;
        } else {
            *status = JOB_BUSY;
            remaining = host_polls;
            *(volatile int32_t *)operand(JOB_DST) = 0x5a5a5a5a;
        }
    }
    if (*status & JOB_BUSY) {
        if (address != ACC_BASE + JOB_STATUS)
            abort();                    /* a bus error on the chip */
        if (!occupied && !remaining--)
            complete();
    }
    return registers + (address - ACC_BASE) / 4;
}

void host_occupy(int busy)
{
    occupied = busy;
    registers[JOB_STATUS / 4] = busy ? JOB_BUSY : 0;
}

int host_idle(void)
{
    return registers[JOB_CONTROL / 4] != JOB_START && !(registers[JOB_STATUS / 4] & JOB_BUSY);
}
