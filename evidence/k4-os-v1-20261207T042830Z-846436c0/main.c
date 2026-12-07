#include "fault_os.h"

#if defined(__riscv)
#include "mmio.h"
#else
#include <stdio.h>
#endif

#ifndef FV_OS_TEST_POLICY
#define FV_OS_TEST_POLICY FV_OS_ROUND_ROBIN
#endif

#define CHECK(name, condition) do { if (!(condition)) return __LINE__; } while (0)

static fv_os runtime;
static unsigned callback_failures;
static unsigned calls;

static fv_os_action step(fv_os *os, fv_os_id self, unsigned char *work)
{
    (void)os;
    (void)self;
    ++calls;
    return (fv_os_action)work[0];
}

static fv_os_action callback_checks(fv_os *os, fv_os_id self, unsigned char *work)
{
    (void)work;
    uint32_t value = 0x1234;
    callback_failures = (fv_os_dispatch(os, 0) != FV_OS_BUSY)
        | ((fv_os_reset(os) != FV_OS_BUSY) << 1)
        | ((fv_os_cancel(os, self) != FV_OS_BUSY) << 2)
        | ((fv_os_release(os, self) != FV_OS_BUSY) << 3)
        | ((fv_os_receive(os, self, 0) != FV_OS_INVALID) << 4)
        | ((fv_os_receive(os, self, &value) != FV_OS_EMPTY || value != 0x1234) << 5);
    os->workspace[self.slot].guard ^= 1;
    return FV_OS_FINISH;
}

static fv_os_status start(fv_os_action action, uint32_t quota, fv_os_id *id)
{
    unsigned char initial = (unsigned char)action;
    return fv_os_start(&runtime, step, 0, quota, &initial, sizeof initial, id);
}

static int in_state(fv_os_id id, fv_os_state expected)
{
    fv_os_state state;
    return fv_os_get_state(&runtime, id, &state) == FV_OS_OK && state == expected;
}

static unsigned exercise(void)
{
    fv_os_id id, replacement, selected = {12, 7};
    fv_os_id bad = {1, FV_OS_TASK_LIMIT};
    fv_os_id unused = {0, 0};
    fv_os_state state = FV_OS_RUNNING;
    uint32_t value = 0x1234;
    unsigned char initial = FV_OS_FINISH;

    CHECK(null_init, fv_os_init(0, FV_OS_TEST_POLICY) == FV_OS_INVALID);
    CHECK(unknown_policy, fv_os_init(&runtime, (fv_os_policy)2) == FV_OS_INVALID);
    if (fv_os_init(&runtime, FV_OS_TEST_POLICY) != FV_OS_OK)
        return __LINE__;
    CHECK(null_reset, fv_os_reset(0) == FV_OS_INVALID);
    CHECK(null_runtime_start, fv_os_start(0, step, 0, 1, 0, 0, &id) == FV_OS_INVALID);
    CHECK(null_callback, fv_os_start(&runtime, 0, 0, 1, 0, 0, &id) == FV_OS_INVALID);
    CHECK(null_handle_output, fv_os_start(&runtime, step, 0, 1, 0, 0, 0) == FV_OS_INVALID);
    CHECK(zero_dispatch_quota, fv_os_start(&runtime, step, 0, 0, 0, 0, &id) == FV_OS_INVALID);
    CHECK(priority_out_of_range, fv_os_start(&runtime, step, 16, 1, 0, 0, &id) == FV_OS_INVALID);
    CHECK(workspace_too_large, fv_os_start(&runtime, step, 0, 1, &initial,
                                           FV_OS_WORKSPACE_BYTES + 1, &id) == FV_OS_INVALID);
    CHECK(null_nonempty_workspace, fv_os_start(&runtime, step, 0, 1, 0, 1, &id) == FV_OS_INVALID);
    CHECK(null_dispatch, fv_os_dispatch(0, &selected) == FV_OS_INVALID);
    CHECK(empty_dispatch_preserves_output, fv_os_dispatch(&runtime, &selected) == FV_OS_EMPTY
          && selected.generation == 12 && selected.slot == 7);
    CHECK(out_of_range_handle, fv_os_get_state(&runtime, bad, &state) == FV_OS_INVALID
          && state == FV_OS_RUNNING);
    CHECK(unused_handle, fv_os_get_state(&runtime, unused, &state) == FV_OS_INVALID);
    if (start(FV_OS_WAIT, 3, &id) != FV_OS_OK)
        return __LINE__;
    CHECK(null_state_output, fv_os_get_state(&runtime, id, 0) == FV_OS_INVALID);
    CHECK(release_ready, fv_os_release(&runtime, id) == FV_OS_BUSY);
    CHECK(receive_ready, fv_os_receive(&runtime, id, &value) == FV_OS_BUSY && value == 0x1234);
    CHECK(wake_ready, fv_os_wake(&runtime, id) == FV_OS_INVALID);
    if (fv_os_dispatch(&runtime, 0) != FV_OS_OK || !in_state(id, FV_OS_WAITING))
        return __LINE__;
    CHECK(dispatch_waiting, fv_os_dispatch(&runtime, 0) == FV_OS_EMPTY);
    CHECK(receive_waiting, fv_os_receive(&runtime, id, &value) == FV_OS_BUSY);
    CHECK(release_waiting, fv_os_release(&runtime, id) == FV_OS_BUSY);
    for (unsigned i = 0; i < FV_OS_QUEUE_LIMIT; ++i)
        if (fv_os_send(&runtime, id, i) != FV_OS_OK)
            return __LINE__;
    CHECK(mailbox_full, fv_os_send(&runtime, id, 99) == FV_OS_FULL);
    CHECK(send_wakes_receiver, in_state(id, FV_OS_READY));
    if (fv_os_cancel(&runtime, id) != FV_OS_OK)
        return __LINE__;
    CHECK(cancelled_state, in_state(id, FV_OS_CANCELLED));
    CHECK(cancel_twice, fv_os_cancel(&runtime, id) == FV_OS_INVALID);
    CHECK(send_cancelled, fv_os_send(&runtime, id, 1) == FV_OS_INVALID);
    CHECK(wake_cancelled, fv_os_wake(&runtime, id) == FV_OS_INVALID);
    CHECK(dispatch_cancelled, fv_os_dispatch(&runtime, 0) == FV_OS_EMPTY);
    if (fv_os_release(&runtime, id) != FV_OS_OK || start(FV_OS_FINISH, 1, &replacement) != FV_OS_OK)
        return __LINE__;
    CHECK(reuse_advances_generation, id.slot == replacement.slot && id.generation != replacement.generation);
    CHECK(stale_get, fv_os_get_state(&runtime, id, &state) == FV_OS_INVALID);
    CHECK(stale_send, fv_os_send(&runtime, id, 1) == FV_OS_INVALID);
    CHECK(stale_receive, fv_os_receive(&runtime, id, &value) == FV_OS_INVALID);
    CHECK(stale_cancel, fv_os_cancel(&runtime, id) == FV_OS_INVALID);
    CHECK(stale_release, fv_os_release(&runtime, id) == FV_OS_INVALID);
    CHECK(stale_wake, fv_os_wake(&runtime, id) == FV_OS_INVALID);
    if (fv_os_dispatch(&runtime, 0) != FV_OS_OK)
        return __LINE__;
    CHECK(finish_on_final_dispatch, in_state(replacement, FV_OS_DONE));
    CHECK(send_finished, fv_os_send(&runtime, replacement, 1) == FV_OS_INVALID);
    if (fv_os_reset(&runtime) != FV_OS_OK || start(FV_OS_YIELD, 1, &id) != FV_OS_OK
            || fv_os_dispatch(&runtime, 0) != FV_OS_OK)
        return __LINE__;
    CHECK(yield_exhausts_quota, in_state(id, FV_OS_ERROR));
    if (fv_os_release(&runtime, id) != FV_OS_OK || start(FV_OS_WAIT, 1, &id) != FV_OS_OK
            || fv_os_dispatch(&runtime, 0) != FV_OS_OK)
        return __LINE__;
    CHECK(wait_exhausts_quota, in_state(id, FV_OS_ERROR));
    if (fv_os_release(&runtime, id) != FV_OS_OK || start(FV_OS_FAIL, 2, &id) != FV_OS_OK
            || fv_os_dispatch(&runtime, 0) != FV_OS_OK)
        return __LINE__;
    CHECK(explicit_failure, in_state(id, FV_OS_ERROR));
    if (fv_os_release(&runtime, id) != FV_OS_OK || start((fv_os_action)255, 2, &id) != FV_OS_OK
            || fv_os_dispatch(&runtime, 0) != FV_OS_OK)
        return __LINE__;
    CHECK(unknown_action, in_state(id, FV_OS_ERROR));
    if (fv_os_release(&runtime, id) != FV_OS_OK || start(FV_OS_FINISH, 1, &id) != FV_OS_OK)
        return __LINE__;
    runtime.workspace[id.slot].guard ^= 1;
    unsigned before = calls;
    if (fv_os_dispatch(&runtime, 0) != FV_OS_OK)
        return __LINE__;
    CHECK(preexisting_guard_damage, in_state(id, FV_OS_ERROR) && calls == before);
    if (fv_os_release(&runtime, id) != FV_OS_OK
            || fv_os_start(&runtime, callback_checks, 0, 2, 0, 0, &id) != FV_OS_OK
            || fv_os_dispatch(&runtime, 0) != FV_OS_OK)
        return __LINE__;
    CHECK(reentrant_dispatch, !(callback_failures & 1));
    CHECK(reentrant_reset, !(callback_failures & 2));
    CHECK(cancel_running, !(callback_failures & 4));
    CHECK(release_running, !(callback_failures & 8));
    CHECK(receive_running_null_output, !(callback_failures & 16));
    CHECK(receive_empty_running_queue, !(callback_failures & 32));
    CHECK(callback_guard_damage, in_state(id, FV_OS_ERROR));
    if (fv_os_reset(&runtime) != FV_OS_OK)
        return __LINE__;
    CHECK(reset_invalidates_handles, fv_os_get_state(&runtime, id, &state) == FV_OS_INVALID);
    for (unsigned i = 0; i < FV_OS_TASK_LIMIT; ++i)
        if (start(FV_OS_FINISH, 1, &id) != FV_OS_OK)
            return __LINE__;
    CHECK(pool_full, start(FV_OS_FINISH, 1, &replacement) == FV_OS_FULL);
    if (fv_os_reset(&runtime) != FV_OS_OK)
        return __LINE__;
    runtime.tasks[0].generation = UINT32_MAX;
    CHECK(generation_exhaustion_skips_slot, start(FV_OS_FINISH, 1, &replacement) == FV_OS_OK
          && replacement.slot == 1);
    return 0;
}

int main(void)
{
    unsigned failure = exercise();
#if defined(__riscv)
    if (!failure) {
        REG32(GPIO_OUT) = 7;
        REG32(UART_DATA) = 'N';
        return 1;
    }
    return (int)(failure << 1);
#else
    if (failure)
        fprintf(stderr, "negative.c:%u failed\n", failure);
    else
        puts("FaultOS directed checks passed");
    return failure != 0;
#endif
}
