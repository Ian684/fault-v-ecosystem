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

    volatile int32_t dividend = -12345;
    volatile int32_t divisor = 37;
    volatile uint32_t unsigned_left = 12345, unsigned_right = 37;
    if (dividend / divisor != -333 || dividend % divisor != -24
        || unsigned_left / unsigned_right != 333u || unsigned_left % unsigned_right != 24u
        || unsigned_left * unsigned_right != 456765u)
        return 9;
    completed = 1;
    capture[0] = 0;
    REG32(GPIO_OUT) = (uint32_t)score;
    REG32(UART_DATA) = 'A';
    return 1;
}
