#include "fault_os_job.h"

static fv_os runtime;
static fv_os_job_manager jobs;
const uint32_t left[2] = {0x01020304, 0xff01fe02};
const uint32_t right[2] = {0x01010101, 0x01010101};

static fv_os_action park(fv_os *os, fv_os_id self, unsigned char *workspace)
{
    (void)os;
    (void)self;
    (void)workspace;
    return FV_OS_WAIT;
}

static int drain(void)
{
    for (unsigned i = 0; i < 2048; ++i) {
        fv_os_status result = fv_os_job_service(&jobs, &runtime);
        if (result != FV_OS_BUSY)
            return result == FV_OS_OK;
    }
    return 0;
}

int main(void)
{
    fv_os_id first, second, replacement;
    fv_os_state state;
    fv_os_job_completion completion;
    uint32_t ticket, ignored;
    const uint32_t a = (uint32_t)(uintptr_t)left;
    const uint32_t b = (uint32_t)(uintptr_t)right;
    if (fv_os_init(&runtime, FV_OS_ROUND_ROBIN) != FV_OS_OK || fv_os_job_init(&jobs) != FV_OS_OK
            || fv_os_start(&runtime, park, 0, 4, 0, 0, &first) != FV_OS_OK
            || fv_os_start(&runtime, park, 0, 4, 0, 0, &second) != FV_OS_OK
            || fv_os_dispatch(&runtime, 0) != FV_OS_OK || fv_os_dispatch(&runtime, 0) != FV_OS_OK)
        return 2;
    REG32(GPIO_OUT) = 1;
    if (fv_os_job_submit(&jobs, &runtime, first, FV_JOB_DMA, a, 0, a, 2, &ignored) != FV_OS_INVALID
            || fv_os_job_submit(&jobs, &runtime, first, FV_JOB_DMA, a, 0, DMEM_BASE + DMEM_SIZE - 4, 1,
                                &ignored) != FV_OS_INVALID
            || fv_os_job_submit(&jobs, &runtime, first, FV_JOB_DMA, a, 0, SCRATCH_BASE + SCRATCH_SIZE - 4, 2,
                                &ignored) != FV_OS_INVALID
            || fv_os_job_submit(&jobs, &runtime, first, FV_JOB_DMA, a, 0, SCRATCH_BASE, 2, &ticket) != FV_OS_OK
            || fv_os_job_submit(&jobs, &runtime, second, FV_JOB_DOT4, a, b, SCRATCH_BASE + 32, 2, &ignored) != FV_OS_BUSY
            || fv_os_job_take(&jobs, &runtime, second, ticket, &completion) != FV_OS_INVALID
            || fv_os_job_take(&jobs, &runtime, first, ticket, &completion) != FV_OS_EMPTY
            || !drain() || fv_os_get_state(&runtime, first, &state) != FV_OS_OK || state != FV_OS_READY
            || fv_os_job_take(&jobs, &runtime, first, ticket, &completion) != FV_OS_OK
            || completion.hardware_result != FV_JOB_OK || completion.cancelled
            || REG32(SCRATCH_BASE) != left[0] || REG32(SCRATCH_BASE + 4) != left[1]
            || fv_os_job_take(&jobs, &runtime, first, ticket, &completion) != FV_OS_INVALID)
        return 4;
    if (fv_os_job_submit(&jobs, &runtime, first, FV_JOB_DMA, a, 0, SCRATCH_BASE + 16, 2, &ticket) != FV_OS_OK
            || fv_os_job_cancel(&jobs, &runtime, first, ticket) != FV_OS_OK
            || fv_os_job_submit(&jobs, &runtime, second, FV_JOB_DOT4, a, b, SCRATCH_BASE + 32, 2, &ignored) != FV_OS_BUSY
            || !drain() || fv_os_job_take(&jobs, &runtime, first, ticket, &completion) != FV_OS_OK
            || completion.hardware_result != FV_JOB_OK || !completion.cancelled
            || REG32(SCRATCH_BASE + 16) != left[0] || REG32(SCRATCH_BASE + 20) != left[1])
        return 6;
    if (fv_os_job_submit(&jobs, &runtime, second, FV_JOB_DOT4, a, b, SCRATCH_BASE + 32, 2, &ticket) != FV_OS_OK
            || fv_os_reset(&runtime) != FV_OS_OK
            || fv_os_job_take(&jobs, &runtime, second, ticket, &completion) != FV_OS_INVALID
            || !drain() || REG32(SCRATCH_BASE + 32) != 10
            || fv_os_start(&runtime, park, 0, 2, 0, 0, &replacement) != FV_OS_OK
            || fv_os_job_submit(&jobs, &runtime, replacement, FV_JOB_DOT4, a, b, SCRATCH_BASE + 36, 2, &ignored) != FV_OS_OK
            || fv_os_job_take(&jobs, &runtime, replacement, ticket, &completion) != FV_OS_INVALID
            || !drain() || fv_os_job_take(&jobs, &runtime, replacement, ignored, &completion) != FV_OS_OK
            || completion.cancelled || completion.hardware_result != FV_JOB_OK
            || REG32(SCRATCH_BASE + 36) != 10)
        return 8;
#if defined(FV_OS_LIVE_TIMEOUT)
    enum { timeout_words = FV_OS_TIMEOUT_WORDS };
    volatile uint32_t *const input = (volatile uint32_t *)(SCRATCH_BASE + 0x400);
    const uint32_t destination = SCRATCH_BASE + 0x800;
    for (unsigned i = 0; i < timeout_words; ++i)
        input[i] = UINT32_C(0x01020304);
    if (fv_os_job_submit(&jobs, &runtime, replacement, FV_JOB_DMA, SCRATCH_BASE + 0x400, 0,
                         destination, timeout_words, &ticket) != FV_OS_OK
            || fv_os_job_service(&jobs, &runtime) != FV_OS_BUSY
            || fv_os_job_take(&jobs, &runtime, replacement, ticket, &completion) != FV_OS_EMPTY
            || fv_os_job_cancel(&jobs, &runtime, replacement, ticket) != FV_OS_OK
            || !drain()
            || fv_os_job_take(&jobs, &runtime, replacement, ticket, &completion) != FV_OS_OK
            || !completion.cancelled || completion.hardware_result != FV_JOB_OK
            || completion.observation.progress != timeout_words)
        return 10;
    volatile const uint32_t *const output = (volatile const uint32_t *)destination;
    for (unsigned i = 0; i < timeout_words; ++i)
        if (output[i] != UINT32_C(0x01020304))
            return 11;
#endif
#if defined(FV_OS_LIVE_ERROR)
    const uint32_t source = SCRATCH_BASE + 0x400;
    const uint32_t destination = SCRATCH_BASE + 0x800;
    volatile uint32_t *const input = (volatile uint32_t *)source;
    fv_job_observation external;
    for (unsigned i = 0; i < 256; ++i)
        input[i] = UINT32_C(0x01020304);
    REG32(SCRATCH_BASE + 40) = UINT32_C(0x11223344);
    /* The diagnostic fixture reserves DMA directly to exercise cross-engine arbitration. */
    if (fv_job_submit(FV_JOB_DMA, source, 0, destination, 256) != FV_JOB_OK
            || fv_os_job_submit(&jobs, &runtime, replacement, FV_JOB_DOT4, source, b,
                                SCRATCH_BASE + 40, 2, &ticket) != FV_OS_OK
            || !drain()
            || fv_os_job_take(&jobs, &runtime, replacement, ticket, &completion) != FV_OS_OK
            || completion.cancelled || completion.hardware_result != FV_JOB_ERROR
            || completion.observation.status != (JOB_DONE | JOB_ERROR | FV_OS_CONFLICT_STATUS)
            || completion.observation.progress || completion.observation.fault_address
            || REG32(SCRATCH_BASE + 40) != UINT32_C(0x11223344)
            || fv_os_job_take(&jobs, &runtime, replacement, ticket, &completion) != FV_OS_INVALID)
        return 12;
    if (fv_job_wait(FV_JOB_DMA, 2048, &external) != FV_JOB_OK || external.progress != 256
            || fv_job_clear(FV_JOB_DMA) != FV_JOB_OK
            || fv_os_job_submit(&jobs, &runtime, replacement, FV_JOB_DOT4, a, b,
                                SCRATCH_BASE + 40, 2, &ticket) != FV_OS_OK
            || !drain() || fv_os_job_take(&jobs, &runtime, replacement, ticket, &completion) != FV_OS_OK
            || completion.hardware_result != FV_JOB_OK || REG32(SCRATCH_BASE + 40) != 10)
        return 13;
#endif
    REG32(GPIO_OUT) = 2;
    REG32(GPIO_OUT) = 7;
#if defined(FV_K4_FIFO)
    REG32(0x20002008u) = external.progress;
    REG32(0x20002008u) = REG32(SCRATCH_BASE + 40);
#endif
    REG32(UART_DATA) = 'J';
    return 1;
}
