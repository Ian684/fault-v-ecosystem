#include "fault_os.h"

static const uint32_t workspace_guard = UINT32_C(0x46305634);

static int terminal(fv_os_state state)
{
    return state == FV_OS_DONE || state == FV_OS_ERROR || state == FV_OS_CANCELLED;
}

static int valid(const fv_os *os, fv_os_id id)
{
    return os && id.slot < FV_OS_TASK_LIMIT && os->tasks[id.slot].state != FV_OS_UNUSED
        && os->tasks[id.slot].generation == id.generation;
}

fv_os_status fv_os_init(fv_os *os, fv_os_policy policy)
{
    if (!os || (policy != FV_OS_ROUND_ROBIN && policy != FV_OS_PRIORITY_AGING))
        return FV_OS_INVALID;
    for (unsigned i = 0; i < FV_OS_TASK_LIMIT; ++i) {
        os->tasks[i].state = FV_OS_UNUSED;
        os->tasks[i].generation = 0;
    }
    os->cursor = 0;
    os->policy = policy;
    os->dispatching = 0;
    return FV_OS_OK;
}

fv_os_status fv_os_reset(fv_os *os)
{
    if (!os)
        return FV_OS_INVALID;
    if (os->dispatching)
        return FV_OS_BUSY;
    for (unsigned i = 0; i < FV_OS_TASK_LIMIT; ++i)
        os->tasks[i].state = FV_OS_UNUSED;
    os->cursor = 0;
    return FV_OS_OK;
}

fv_os_status fv_os_start(fv_os *os, fv_os_step step, unsigned priority, uint32_t dispatch_limit,
                         const void *initial, size_t initial_bytes, fv_os_id *id)
{
    if (!os || !step || !id || !dispatch_limit || priority > 15
            || initial_bytes > FV_OS_WORKSPACE_BYTES || (initial_bytes && !initial))
        return FV_OS_INVALID;
    for (unsigned i = 0; i < FV_OS_TASK_LIMIT; ++i) {
        fv_os_task *task = os->tasks + i;
        if (task->state != FV_OS_UNUSED || task->generation == UINT32_MAX)
            continue;
        const unsigned char *bytes = initial;
        for (size_t j = 0; j < FV_OS_WORKSPACE_BYTES; ++j)
            os->workspace[i].bytes[j] = j < initial_bytes ? bytes[j] : 0;
        os->workspace[i].guard = workspace_guard;
        task->step = step;
        task->remaining = dispatch_limit;
        task->first = task->count = task->age = 0;
        task->priority = (uint8_t)priority;
        task->state = FV_OS_READY;
        *id = (fv_os_id){++task->generation, i};
        return FV_OS_OK;
    }
    return FV_OS_FULL;
}

fv_os_status fv_os_get_state(const fv_os *os, fv_os_id id, fv_os_state *state)
{
    if (!valid(os, id) || !state)
        return FV_OS_INVALID;
    *state = os->tasks[id.slot].state;
    return FV_OS_OK;
}

fv_os_status fv_os_dispatch(fv_os *os, fv_os_id *selected)
{
    if (!os)
        return FV_OS_INVALID;
    if (os->dispatching)
        return FV_OS_BUSY;
    unsigned chosen = FV_OS_TASK_LIMIT, score = 0;
    for (unsigned offset = 0; offset < FV_OS_TASK_LIMIT; ++offset) {
        unsigned i = (os->cursor + offset) % FV_OS_TASK_LIMIT;
        fv_os_task *task = os->tasks + i;
        if (task->state != FV_OS_READY)
            continue;
        unsigned candidate = task->priority + task->age;
        if (chosen == FV_OS_TASK_LIMIT || (os->policy == FV_OS_PRIORITY_AGING && candidate > score)) {
            chosen = i;
            score = candidate;
        }
    }
    if (chosen == FV_OS_TASK_LIMIT)
        return FV_OS_EMPTY;
    for (unsigned i = 0; i < FV_OS_TASK_LIMIT; ++i)
        if (i != chosen && os->tasks[i].state == FV_OS_READY && os->tasks[i].age < UINT8_MAX)
            ++os->tasks[i].age;
    fv_os_task *task = os->tasks + chosen;
    fv_os_id id = {task->generation, chosen};
    task->age = 0;
    task->state = FV_OS_RUNNING;
    os->dispatching = 1;
    os->cursor = (chosen + 1) % FV_OS_TASK_LIMIT;
    --task->remaining;
    fv_os_storage *work = os->workspace + chosen;
    fv_os_action action = work->guard == workspace_guard ? task->step(os, id, work->bytes) : FV_OS_FAIL;
    os->dispatching = 0;
    if (work->guard != workspace_guard)
        task->state = FV_OS_ERROR;
    else if (action == FV_OS_FINISH)
        task->state = FV_OS_DONE;
    else if (!task->remaining || (action != FV_OS_YIELD && action != FV_OS_WAIT))
        task->state = FV_OS_ERROR;
    else
        task->state = action == FV_OS_WAIT && !task->count ? FV_OS_WAITING : FV_OS_READY;
    if (selected)
        *selected = id;
    return FV_OS_OK;
}

fv_os_status fv_os_cancel(fv_os *os, fv_os_id id)
{
    if (!valid(os, id) || terminal(os->tasks[id.slot].state))
        return FV_OS_INVALID;
    if (os->tasks[id.slot].state == FV_OS_RUNNING)
        return FV_OS_BUSY;
    os->tasks[id.slot].state = FV_OS_CANCELLED;
    return FV_OS_OK;
}

fv_os_status fv_os_release(fv_os *os, fv_os_id id)
{
    if (!valid(os, id))
        return FV_OS_INVALID;
    if (!terminal(os->tasks[id.slot].state))
        return FV_OS_BUSY;
    os->tasks[id.slot].state = FV_OS_UNUSED;
    return FV_OS_OK;
}

fv_os_status fv_os_send(fv_os *os, fv_os_id receiver, uint32_t message)
{
    if (!valid(os, receiver) || terminal(os->tasks[receiver.slot].state))
        return FV_OS_INVALID;
    fv_os_task *task = os->tasks + receiver.slot;
    if (task->count == FV_OS_QUEUE_LIMIT)
        return FV_OS_FULL;
    task->mailbox[(task->first + task->count) % FV_OS_QUEUE_LIMIT] = message;
    ++task->count;
    if (task->state == FV_OS_WAITING)
        task->state = FV_OS_READY;
    return FV_OS_OK;
}

fv_os_status fv_os_receive(fv_os *os, fv_os_id self, uint32_t *message)
{
    if (!valid(os, self) || !message)
        return FV_OS_INVALID;
    fv_os_task *task = os->tasks + self.slot;
    if (task->state != FV_OS_RUNNING)
        return FV_OS_BUSY;
    if (!task->count)
        return FV_OS_EMPTY;
    *message = task->mailbox[task->first];
    task->first = (task->first + 1) % FV_OS_QUEUE_LIMIT;
    --task->count;
    return FV_OS_OK;
}

fv_os_status fv_os_wake(fv_os *os, fv_os_id id)
{
    if (!valid(os, id) || os->tasks[id.slot].state != FV_OS_WAITING)
        return FV_OS_INVALID;
    os->tasks[id.slot].state = FV_OS_READY;
    return FV_OS_OK;
}
