#include "fault_os_job.h"

static int owns(const fv_os_job_manager *manager, fv_os_id owner, uint32_t ticket)
{
    return manager && manager->state != FV_OS_JOB_FREE && ticket == manager->generation
        && owner.slot == manager->owner.slot && owner.generation == manager->owner.generation;
}

static int runnable(const fv_os *os, fv_os_id owner)
{
    fv_os_state state;
    return fv_os_get_state(os, owner, &state) == FV_OS_OK
        && (state == FV_OS_READY || state == FV_OS_RUNNING || state == FV_OS_WAITING);
}

static int overlaps(uint32_t left, uint32_t left_bytes, uint32_t right, uint32_t right_bytes)
{
    return left <= right ? right - left < left_bytes : left - right < right_bytes;
}

static int contains(uint32_t base, uint32_t length, uint32_t address, uint32_t bytes)
{
    return bytes <= length && address >= base && address - base <= length - bytes;
}

static int job_buffer(uint32_t address, uint32_t bytes)
{
    /* The SDK linker reserves the last KiB of DMEM as the shared stack. */
    return contains(DMEM_BASE, DMEM_SIZE - 1024, address, bytes)
        || contains(SCRATCH_BASE, SCRATCH_SIZE, address, bytes);
}

fv_os_status fv_os_job_init(fv_os_job_manager *manager)
{
    if (!manager)
        return FV_OS_INVALID;
    fv_job_observation ignored;
    if (fv_job_wait(FV_JOB_DMA, 1, &ignored) != FV_JOB_IDLE
            || fv_job_wait(FV_JOB_DOT4, 1, &ignored) != FV_JOB_IDLE)
        return FV_OS_BUSY;
    manager->state = FV_OS_JOB_FREE;
    manager->generation = 0;
    return FV_OS_OK;
}

fv_os_status fv_os_job_submit(fv_os_job_manager *manager, const fv_os *os, fv_os_id owner,
                              fv_job_engine engine, uint32_t left, uint32_t right, uint32_t destination,
                              uint32_t words, uint32_t *ticket)
{
    if (!manager || !ticket || !runnable(os, owner) || !words || words > 1024
            || (engine != FV_JOB_DMA && engine != FV_JOB_DOT4))
        return FV_OS_INVALID;
    if (manager->state != FV_OS_JOB_FREE)
        return FV_OS_BUSY;
    if (manager->generation == UINT32_MAX)
        return FV_OS_FULL;
    uint32_t input_bytes = 4 * words;
    uint32_t output_bytes = engine == FV_JOB_DMA ? input_bytes : 4;
    if (!job_buffer(left, input_bytes) || !job_buffer(destination, output_bytes)
            || overlaps(left, input_bytes, destination, output_bytes)
            || (engine == FV_JOB_DOT4 && (!job_buffer(right, input_bytes)
                                         || overlaps(right, input_bytes, destination, output_bytes))))
        return FV_OS_INVALID;
    fv_job_result result = fv_job_submit(engine, left, right, destination, words);
    if (result != FV_JOB_OK)
        return result == FV_JOB_BUSY ? FV_OS_BUSY : FV_OS_INVALID;
    manager->owner = owner;
    manager->engine = engine;
    manager->state = FV_OS_JOB_ACTIVE;
    *ticket = ++manager->generation;
    return FV_OS_OK;
}

fv_os_status fv_os_job_cancel(fv_os_job_manager *manager, const fv_os *os, fv_os_id owner, uint32_t ticket)
{
    if (!owns(manager, owner, ticket) || !runnable(os, owner))
        return FV_OS_INVALID;
    if (manager->state != FV_OS_JOB_ACTIVE)
        return FV_OS_BUSY;
    manager->state = FV_OS_JOB_DRAINING;
    return FV_OS_OK;
}

fv_os_status fv_os_job_service(fv_os_job_manager *manager, fv_os *os)
{
    if (!manager || !os)
        return FV_OS_INVALID;
    if (manager->state == FV_OS_JOB_FREE)
        return FV_OS_EMPTY;
    int has_owner = runnable(os, manager->owner);
    if (manager->state == FV_OS_JOB_RESULT) {
        if (!has_owner)
            manager->state = FV_OS_JOB_FREE;
        return FV_OS_OK;
    }
    if (!has_owner)
        manager->state = FV_OS_JOB_DRAINING;
    fv_job_observation observed;
    fv_job_result result = fv_job_wait(manager->engine, 1, &observed);
    if (result == FV_JOB_TIMEOUT)
        return FV_OS_BUSY;
    if ((result == FV_JOB_OK || result == FV_JOB_ERROR) && fv_job_clear(manager->engine) != FV_JOB_OK)
        return FV_OS_BUSY;
    if (!has_owner) {
        manager->state = FV_OS_JOB_FREE;
        return FV_OS_OK;
    }
    manager->completion.hardware_result = result;
    manager->completion.observation.status = observed.status;
    manager->completion.observation.progress = observed.progress;
    manager->completion.observation.fault_address = observed.fault_address;
    manager->completion.cancelled = manager->state == FV_OS_JOB_DRAINING;
    manager->state = FV_OS_JOB_RESULT;
    fv_os_wake(os, manager->owner);
    return FV_OS_OK;
}

fv_os_status fv_os_job_take(fv_os_job_manager *manager, const fv_os *os, fv_os_id owner, uint32_t ticket,
                            fv_os_job_completion *completion)
{
    if (!completion || !owns(manager, owner, ticket) || !runnable(os, owner))
        return FV_OS_INVALID;
    if (manager->state != FV_OS_JOB_RESULT)
        return FV_OS_EMPTY;
    completion->hardware_result = manager->completion.hardware_result;
    completion->observation.status = manager->completion.observation.status;
    completion->observation.progress = manager->completion.observation.progress;
    completion->observation.fault_address = manager->completion.observation.fault_address;
    completion->cancelled = manager->completion.cancelled;
    manager->state = FV_OS_JOB_FREE;
    return FV_OS_OK;
}
