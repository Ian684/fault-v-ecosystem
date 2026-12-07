#ifndef FAULT_OS_JOB_H
#define FAULT_OS_JOB_H

#include "fault_os.h"
#include "fault_v_job.h"

typedef enum {
    FV_OS_JOB_FREE, FV_OS_JOB_ACTIVE, FV_OS_JOB_DRAINING, FV_OS_JOB_RESULT
} fv_os_job_state;

typedef struct {
    fv_job_result hardware_result;
    fv_job_observation observation;
    uint8_t cancelled;
} fv_os_job_completion;

typedef struct {
    fv_os_job_state state;
    fv_os_id owner;
    fv_job_engine engine;
    uint32_t generation;
    fv_os_job_completion completion;
} fv_os_job_manager;

/* Initialize once while both engines are idle. All SDK job calls then use this owner. */
fv_os_status fv_os_job_init(fv_os_job_manager *manager);
fv_os_status fv_os_job_submit(fv_os_job_manager *manager, const fv_os *os, fv_os_id owner,
                              fv_job_engine engine, uint32_t left, uint32_t right, uint32_t destination,
                              uint32_t words, uint32_t *ticket);
fv_os_status fv_os_job_cancel(fv_os_job_manager *manager, const fv_os *os, fv_os_id owner, uint32_t ticket);
fv_os_status fv_os_job_service(fv_os_job_manager *manager, fv_os *os);
fv_os_status fv_os_job_take(fv_os_job_manager *manager, const fv_os *os, fv_os_id owner, uint32_t ticket,
                            fv_os_job_completion *completion);

#endif
