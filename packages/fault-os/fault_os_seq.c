#include "fault_os_seq.h"

static int owns(const fv_os_seq_manager *manager, fv_os_id owner, uint32_t ticket)
{
    return manager && manager->state != FV_OS_SEQ_FREE && ticket == manager->generation
        && owner.slot == manager->owner.slot && owner.generation == manager->owner.generation;
}

static int runnable(const fv_os *os, fv_os_id owner)
{
    fv_os_state state;
    return fv_os_get_state(os, owner, &state) == FV_OS_OK
        && (state == FV_OS_READY || state == FV_OS_RUNNING || state == FV_OS_WAITING);
}

static uint32_t settle(void)
{
    uint32_t status;
    do
        status = FV_SEQ_STAT(0);
    while (status & FV_SEQ_BUSY);
    return status;
}

static fv_os_status epoch(fv_os_seq_manager *manager)
{
    FV_SEQ_CMD = (uint32_t)FV_SEQ_OP_EPOCH << 20;
    uint32_t status = settle();
    if ((status & (FV_SEQ_ERROR | FV_SEQ_INITED)) != FV_SEQ_INITED)
        return FV_OS_INVALID;
    manager->epoch = status >> 16;
    manager->faulted = 0;
    return FV_OS_OK;
}

fv_os_status fv_os_seq_init(fv_os_seq_manager *manager, const uint16_t *addresses, const unsigned int *values,
                            uint32_t count)
{
    if (!manager || (count && (!addresses || !values)))
        return FV_OS_INVALID;
    if (FV_SEQ_STAT(0) & FV_SEQ_BUSY)
        return FV_OS_BUSY;
    for (uint32_t i = 0; i < 16; ++i)
        manager->kinds[i] = 0xFFu;
    for (uint32_t i = 0; i < count; ++i) {
        if (addresses[i] > 0xFFu)
            return FV_OS_INVALID;
        FV_SEQ_CFG(addresses[i]) = values[i];
        if (addresses[i] >= 0x40u && (addresses[i] & 7u) == 0 && addresses[i] < 0x40u + 8u * 16u)   /* entry kind */
            manager->kinds[(addresses[i] - 0x40u) >> 3] = (uint8_t)(values[i] & 3u);
    }
    manager->state = FV_OS_SEQ_FREE;
    manager->generation = 0;
    return epoch(manager);
}

fv_os_status fv_os_seq_submit(fv_os_seq_manager *manager, const fv_os *os, fv_os_id owner, uint32_t op,
                              uint32_t id, uint32_t argument, uint32_t *ticket)
{
    if (!manager || !ticket || !runnable(os, owner) || op == FV_SEQ_OP_EPOCH || op > FV_SEQ_OP_RELEASE
            || id > 15 || argument > 0xFFFFu)
        return FV_OS_INVALID;
    if (manager->state != FV_OS_SEQ_FREE)
        return FV_OS_BUSY;
    if (manager->faulted || (FV_SEQ_STAT(0) & FV_SEQ_ERROR))
        return FV_OS_INVALID;                     /* sticky error: recover (EPOCH) first */
    if (manager->generation == UINT32_MAX)
        return FV_OS_FULL;
    manager->epoch = manager->job_epoch = FV_SEQ_STAT(0) >> 16;
    manager->job_cancellable = op == FV_SEQ_OP_RUN && manager->kinds[id] != 0xFFu && manager->kinds[id] != 0;
    manager->jobs_before = FV_SEQ_STAT(1);
    manager->owner = owner;
    manager->state = FV_OS_SEQ_ACTIVE;
    *ticket = ++manager->generation;
    FV_SEQ_CMD = op << 20 | id << 16 | argument;  /* the store completes when the idle sequencer accepts it */
    return FV_OS_OK;
}

fv_os_status fv_os_seq_cancel(fv_os_seq_manager *manager, const fv_os *os, fv_os_id owner, uint32_t ticket)
{
    if (!owns(manager, owner, ticket) || !runnable(os, owner))
        return FV_OS_INVALID;
    if (manager->state != FV_OS_SEQ_ACTIVE)
        return FV_OS_BUSY;
    if (!manager->job_cancellable)
        return FV_OS_INVALID;                     /* INPUT/RELEASE/CONV: the hardware cannot abort them */
    FV_SEQ_CANCEL = 1;                            /* a no-op unless the job still runs (see the header) */
    manager->state = FV_OS_SEQ_DRAINING;
    return FV_OS_OK;
}

fv_os_status fv_os_seq_service(fv_os_seq_manager *manager, fv_os *os)
{
    if (!manager || !os)
        return FV_OS_INVALID;
    if (manager->state == FV_OS_SEQ_FREE)
        return FV_OS_EMPTY;
    int has_owner = runnable(os, manager->owner);
    if (manager->state == FV_OS_SEQ_RESULT) {
        if (!has_owner)
            manager->state = FV_OS_SEQ_FREE;
        return FV_OS_OK;
    }
    uint32_t status = FV_SEQ_STAT(0);
    if (status & FV_SEQ_BUSY)
        return FV_OS_BUSY;
    if (status >> 16 != manager->job_epoch) {         /* reset or EPOCH underneath: the result belongs to no one */
        manager->state = FV_OS_SEQ_FREE;
        return FV_OS_OK;
    }
    uint32_t jobs = FV_SEQ_STAT(1) - manager->jobs_before;
    if (status & FV_SEQ_ERROR)
        manager->faulted = 1;
    if (!has_owner) {
        manager->state = FV_OS_SEQ_FREE;
        return FV_OS_OK;
    }
    manager->completion.status = status;
    manager->completion.jobs_delta = jobs;
    manager->completion.cancelled = manager->state == FV_OS_SEQ_DRAINING;
    manager->completion.outcome = (status & FV_SEQ_ERROR) ? FV_OS_SEQ_FAILED : FV_OS_SEQ_DONE;
    manager->state = FV_OS_SEQ_RESULT;
    fv_os_wake(os, manager->owner);
    return FV_OS_OK;
}

fv_os_status fv_os_seq_take(fv_os_seq_manager *manager, const fv_os *os, fv_os_id owner, uint32_t ticket,
                            fv_os_seq_completion *completion)
{
    if (!completion || !owns(manager, owner, ticket) || !runnable(os, owner))
        return FV_OS_INVALID;
    if (manager->state != FV_OS_SEQ_RESULT)
        return FV_OS_EMPTY;
    *completion = manager->completion;
    manager->state = FV_OS_SEQ_FREE;
    return FV_OS_OK;
}

fv_os_status fv_os_seq_recover(fv_os_seq_manager *manager)
{
    if (!manager)
        return FV_OS_INVALID;
    if (manager->state != FV_OS_SEQ_FREE)
        return FV_OS_BUSY;
    return epoch(manager);
}
