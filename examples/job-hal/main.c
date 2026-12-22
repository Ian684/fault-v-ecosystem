#include "fault_v_job.h"

static volatile uint32_t left[] = {0x01020304, 0xff01fe02};
static volatile uint32_t right[] = {0xff01fe02, 0x01020304};
static _Alignas(4) int16_t samples[2], copied[2];    /* ordinary buffers: the driver keeps them in step */

static int check_ordinary_buffers(void)
{
    for (int16_t round = 1; round <= 2; ++round) {
        fv_job_observation observed;
        samples[1] = round;
        if (fv_job_submit(FV_JOB_DMA, (uint32_t)samples, 0, (uint32_t)copied, 1) != FV_JOB_OK
                || fv_job_wait(FV_JOB_DMA, 512, &observed) != FV_JOB_OK || copied[1] != round)
            return 0;
    }
    return 1;
}

#ifdef FV_TEST_LIVE_JOB
static int check_live_job(fv_job_engine engine)
{
    const uint32_t a = DMEM_BASE + 0x400, b = DMEM_BASE + 0x800;
    const uint32_t destination = SCRATCH_BASE + 0x100;
    for (uint32_t i = 0; i < 64; ++i) {
        REG32(a + 4 * i) = 0x01020304;
        REG32(b + 4 * i) = 0xff01fe02;
    }
    fv_job_observation observed;
    if (fv_job_submit(engine, a, b, destination, 64) != FV_JOB_OK
            || fv_job_wait(engine, 1, &observed) != FV_JOB_TIMEOUT
            || !(observed.status & JOB_BUSY)
            || fv_job_clear(engine) != FV_JOB_BUSY
            || fv_job_submit(engine, a, b, destination, 64) != FV_JOB_BUSY
            || fv_job_wait(engine, 512, &observed) != FV_JOB_OK
            || observed.progress != 64 || observed.fault_address
            || fv_job_clear(engine) != FV_JOB_OK)
        return 0;
    if (engine == FV_JOB_DOT4)
        return REG32(destination) == 192;
    return REG32(destination) == 0x01020304 && REG32(destination + 252) == 0x01020304;
}
#endif

int main(void)
{
    uint32_t a = (uint32_t)left, b = (uint32_t)right;
    fv_job_observation observed;
    if (fv_job_wait(FV_JOB_DMA, 1, &observed) != FV_JOB_IDLE
            || fv_job_wait(FV_JOB_DMA, 0, &observed) != FV_JOB_TIMEOUT
            || fv_job_submit(FV_JOB_DMA, a, 0, SCRATCH_BASE, 0) != FV_JOB_INVALID)
        return 2;
    if (fv_job_submit(FV_JOB_DMA, a, 0, a, 2) != FV_JOB_OK
            || fv_job_wait(FV_JOB_DMA, 512, &observed) != FV_JOB_ERROR
            || observed.status != (JOB_OVERLAP_STATUS | JOB_DONE | JOB_ERROR)
            || observed.progress || observed.fault_address || fv_job_clear(FV_JOB_DMA))
        return 2;
    if (fv_job_submit(FV_JOB_DMA, a, 0, SCRATCH_BASE, 2) != FV_JOB_OK
            || fv_job_wait(FV_JOB_DMA, 512, &observed) != FV_JOB_OK
            || observed.progress != 2 || REG32(SCRATCH_BASE) != left[0]
            || REG32(SCRATCH_BASE + 4) != left[1])
        return 2;
    if (fv_job_submit(FV_JOB_DOT4, a, b, SCRATCH_BASE + 16, 2) != FV_JOB_OK
            || fv_job_wait(FV_JOB_DOT4, 512, &observed) != FV_JOB_OK
            || observed.progress != 2 || REG32(SCRATCH_BASE + 16) != 6
            || fv_job_clear(FV_JOB_DOT4) || !check_ordinary_buffers())
        return 2;
#ifdef FV_TEST_LIVE_JOB
    if (!check_live_job(FV_JOB_DMA) || !check_live_job(FV_JOB_DOT4))
        return 3;
#endif
    REG32(GPIO_OUT) = 9;
    REG32(UART_DATA) = 'J';
    return 1;
}
