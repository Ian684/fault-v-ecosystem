#include "fault_v_isa.h"
#include "fault_v_job.h"

volatile uint32_t capture[] = {0x04030201u, 0x0403feffu};
static volatile uint32_t completed;

int main(void)
{
    fv_job_observation observed;
    volatile const uint32_t *const copied = (volatile const uint32_t *)SCRATCH_BASE;
    if (completed || capture[0] != 0x04030201u || capture[1] != 0x0403feffu)
        return 2;
    if (fv_job_submit(FV_JOB_DMA, (uint32_t)capture, 0, SCRATCH_BASE, 2) != FV_JOB_OK ||
        fv_job_wait(FV_JOB_DMA, 256, &observed) != FV_JOB_OK || observed.progress != 2)
        return 3;
    int32_t score = fv_isa_dot4(copied[0], 0x01010101u) + fv_isa_dot4(copied[1], 0x01010101u);
    if (score != 14)
        return 4;
    completed = 1;
    capture[0] = 0;
    REG32(GPIO_OUT) = (uint32_t)score;
    REG32(UART_DATA) = 'A';
#if defined(FV_SCENARIO_A_K4_TELEMETRY)
    REG32(0x20002008u) = copied[0];
    REG32(0x20002008u) = copied[1];
    REG32(0x20002008u) = (uint32_t)score;
    REG32(0x20002008u) = observed.progress;
#endif
    return 1;
}
