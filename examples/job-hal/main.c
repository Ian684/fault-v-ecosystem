#include "fault_v_job.h"

static volatile uint32_t left[] = {0x01020304, 0xff01fe02};
static volatile uint32_t right[] = {0xff01fe02, 0x01020304};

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
            || fv_job_clear(FV_JOB_DOT4))
        return 2;
    REG32(GPIO_OUT) = 9;
    REG32(UART_DATA) = 'J';
    return 1;
}
