#ifndef FAULT_OS_H
#define FAULT_OS_H

#include <stddef.h>
#include <stdint.h>

enum { FV_OS_TASK_LIMIT = 4, FV_OS_QUEUE_LIMIT = 4, FV_OS_WORKSPACE_BYTES = 128 };

typedef enum {
    FV_OS_OK, FV_OS_INVALID, FV_OS_FULL, FV_OS_EMPTY, FV_OS_BUSY
} fv_os_status;

typedef enum {
    FV_OS_UNUSED, FV_OS_READY, FV_OS_RUNNING, FV_OS_WAITING, FV_OS_DONE, FV_OS_ERROR, FV_OS_CANCELLED
} fv_os_state;

typedef enum {
    FV_OS_YIELD, FV_OS_WAIT, FV_OS_FINISH, FV_OS_FAIL
} fv_os_action;

typedef enum {
    FV_OS_ROUND_ROBIN, FV_OS_PRIORITY_AGING
} fv_os_policy;

typedef struct {
    uint32_t generation;
    unsigned slot;
} fv_os_id;

typedef struct fv_os fv_os;
typedef fv_os_action (*fv_os_step)(fv_os *os, fv_os_id self, unsigned char *workspace);

typedef struct {
    fv_os_step step;
    fv_os_state state;
    uint32_t generation;
    uint32_t remaining;
    uint32_t mailbox[FV_OS_QUEUE_LIMIT];
    uint8_t first, count, priority, age;
} fv_os_task;

typedef struct {
    _Alignas(16) unsigned char bytes[FV_OS_WORKSPACE_BYTES];
    uint32_t guard;
} fv_os_storage;

struct fv_os {
    fv_os_task tasks[FV_OS_TASK_LIMIT];
    fv_os_storage workspace[FV_OS_TASK_LIMIT];
    unsigned cursor;
    fv_os_policy policy;
    unsigned dispatching;
};

fv_os_status fv_os_init(fv_os *os, fv_os_policy policy);
fv_os_status fv_os_reset(fv_os *os);
fv_os_status fv_os_start(fv_os *os, fv_os_step step, unsigned priority, uint32_t dispatch_limit,
                         const void *initial, size_t initial_bytes, fv_os_id *id);
fv_os_status fv_os_get_state(const fv_os *os, fv_os_id id, fv_os_state *state);
fv_os_status fv_os_dispatch(fv_os *os, fv_os_id *selected);
fv_os_status fv_os_cancel(fv_os *os, fv_os_id id);
fv_os_status fv_os_release(fv_os *os, fv_os_id id);
fv_os_status fv_os_send(fv_os *os, fv_os_id receiver, uint32_t message);
fv_os_status fv_os_receive(fv_os *os, fv_os_id self, uint32_t *message);
fv_os_status fv_os_wake(fv_os *os, fv_os_id id);

#endif
