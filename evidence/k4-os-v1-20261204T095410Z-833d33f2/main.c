#include "fault_os.h"

#if defined(__riscv)
#include "mmio.h"
#endif

#ifndef FV_OS_TEST_POLICY
#define FV_OS_TEST_POLICY FV_OS_ROUND_ROBIN
#endif

enum { TASKS = 3, WORK = 384 };
static fv_os runtime;
static unsigned counters[TASKS];

static fv_os_action counted_step(fv_os *os, fv_os_id self, unsigned char *workspace)
{
    unsigned task = workspace[0];
    if (task >= TASKS || self.slot != task || fv_os_reset(os) != FV_OS_BUSY)
        return FV_OS_FAIL;
    return ++counters[task] == WORK ? FV_OS_FINISH : FV_OS_YIELD;
}

static fv_os_action mailbox_step(fv_os *os, fv_os_id self, unsigned char *workspace)
{
    uint32_t value;
    fv_os_status read = fv_os_receive(os, self, &value);
    if (read == FV_OS_EMPTY)
        return FV_OS_WAIT;
    if (read != FV_OS_OK || value != workspace[0] + 100u
            || fv_os_cancel(os, self) != FV_OS_BUSY || fv_os_dispatch(os, 0) != FV_OS_BUSY)
        return FV_OS_FAIL;
    return ++workspace[0] == FV_OS_QUEUE_LIMIT ? FV_OS_FINISH : FV_OS_WAIT;
}

static fv_os_action damage_guard(fv_os *os, fv_os_id self, unsigned char *workspace)
{
    (void)workspace;
    os->workspace[self.slot].guard ^= 1;
    return FV_OS_FINISH;
}

static int exercise_mailbox(void)
{
    fv_os_id id;
    fv_os_state state;
    if (fv_os_start(&runtime, mailbox_step, 0, 8, 0, 0, &id) != FV_OS_OK
            || fv_os_dispatch(&runtime, 0) != FV_OS_OK
            || fv_os_get_state(&runtime, id, &state) != FV_OS_OK || state != FV_OS_WAITING
            || fv_os_dispatch(&runtime, 0) != FV_OS_EMPTY
            || fv_os_wake(&runtime, id) != FV_OS_OK || fv_os_dispatch(&runtime, 0) != FV_OS_OK)
        return 2;
    for (unsigned i = 0; i < FV_OS_QUEUE_LIMIT; ++i)
        if (fv_os_send(&runtime, id, 100 + i) != FV_OS_OK)
            return 3;
    for (unsigned i = 0; i < 16; ++i)
        if (fv_os_send(&runtime, id, 0) != FV_OS_FULL)
            return 4;
    for (unsigned i = 0; i < FV_OS_QUEUE_LIMIT; ++i)
        if (fv_os_dispatch(&runtime, 0) != FV_OS_OK)
            return 5;
    if (fv_os_get_state(&runtime, id, &state) != FV_OS_OK || state != FV_OS_DONE
            || fv_os_release(&runtime, id) != FV_OS_OK)
        return 6;
    fv_os_id replacement;
    if (fv_os_start(&runtime, mailbox_step, 0, 1, 0, 0, &replacement) != FV_OS_OK
            || fv_os_send(&runtime, id, 100) != FV_OS_INVALID
            || fv_os_dispatch(&runtime, 0) != FV_OS_OK
            || fv_os_get_state(&runtime, replacement, &state) != FV_OS_OK || state != FV_OS_ERROR
            || fv_os_release(&runtime, replacement) != FV_OS_OK)
        return 7;
    return 0;
}

static int exercise_pool(void)
{
    fv_os_id ids[FV_OS_TASK_LIMIT], unused;
    for (unsigned i = 0; i < FV_OS_TASK_LIMIT; ++i)
        if (fv_os_start(&runtime, mailbox_step, 0, 1, 0, 0, &ids[i]) != FV_OS_OK)
            return 8;
    for (unsigned i = 0; i < 16; ++i)
        if (fv_os_start(&runtime, mailbox_step, 0, 1, 0, 0, &unused) != FV_OS_FULL
                || fv_os_start(&runtime, mailbox_step, 0, 1, ids, FV_OS_WORKSPACE_BYTES + i + 1, &unused) != FV_OS_INVALID)
            return 9;
    if (fv_os_cancel(&runtime, ids[0]) != FV_OS_OK || fv_os_release(&runtime, ids[0]) != FV_OS_OK
            || fv_os_reset(&runtime) != FV_OS_OK)
        return 10;
    for (unsigned i = 0; i < FV_OS_TASK_LIMIT; ++i)
        if (fv_os_send(&runtime, ids[i], 0) != FV_OS_INVALID)
            return 11;
    fv_os_state state;
    if (fv_os_start(&runtime, damage_guard, 0, 1, 0, 0, &unused) != FV_OS_OK
            || fv_os_dispatch(&runtime, 0) != FV_OS_OK
            || fv_os_get_state(&runtime, unused, &state) != FV_OS_OK || state != FV_OS_ERROR
            || fv_os_reset(&runtime) != FV_OS_OK)
        return 17;
    return 0;
}

static int exercise_dispatch(void)
{
    fv_os_id tasks[TASKS];
    unsigned last[TASKS] = {0, 0, 0};
    for (unsigned char i = 0; i < TASKS; ++i)
        if (fv_os_start(&runtime, counted_step, i * 7, WORK, &i, sizeof(i), &tasks[i]) != FV_OS_OK)
            return 12;
    for (unsigned quantum = 1; quantum <= TASKS * WORK; ++quantum) {
        fv_os_id chosen;
        unsigned want = (quantum - 1) % TASKS;
        if (fv_os_dispatch(&runtime, &chosen) != FV_OS_OK || chosen.slot >= TASKS
                || chosen.generation != tasks[chosen.slot].generation || quantum - last[chosen.slot] > 64
                || (FV_OS_TEST_POLICY == FV_OS_ROUND_ROBIN && chosen.slot != want))
            return 13;
        last[chosen.slot] = quantum;
    }
    for (unsigned i = 0; i < TASKS; ++i) {
        fv_os_state state;
        if (counters[i] != WORK || fv_os_get_state(&runtime, tasks[i], &state) != FV_OS_OK || state != FV_OS_DONE)
            return 14;
    }
    return fv_os_dispatch(&runtime, 0) == FV_OS_EMPTY ? 0 : 15;
}

int main(void)
{
    if (fv_os_init(&runtime, FV_OS_TEST_POLICY) != FV_OS_OK)
        return 16;
    int result = exercise_mailbox();
    if (!result)
        result = exercise_pool();
#if defined(__riscv)
    REG32(GPIO_OUT) = 1;
#endif
    if (!result)
        result = exercise_dispatch();
#if defined(__riscv)
    REG32(GPIO_OUT) = 2;
    if (!result) {
        REG32(GPIO_OUT) = 7;
        REG32(UART_DATA) = 'O';
        return 1;
    }
    return (unsigned)result << 1;
#else
    return result;
#endif
}
