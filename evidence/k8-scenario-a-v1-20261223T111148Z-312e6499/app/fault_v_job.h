#ifndef FAULT_V_JOB_H
#define FAULT_V_JOB_H

#include <stdint.h>
#include "mmio.h"

typedef enum { FV_JOB_DMA, FV_JOB_DOT4 } fv_job_engine;
typedef enum {
    FV_JOB_OK, FV_JOB_INVALID, FV_JOB_BUSY, FV_JOB_ERROR, FV_JOB_TIMEOUT, FV_JOB_IDLE
} fv_job_result;

typedef struct {
    uint32_t status;
    uint32_t progress;
    uint32_t fault_address;
} fv_job_observation;

static inline uint32_t fv_job_base(fv_job_engine engine)
{
    if (engine == FV_JOB_DMA)
        return DMA_BASE;
    if (engine == FV_JOB_DOT4)
        return ACC_BASE;
    return 0;
}

/* An engine reads and writes the buffers without the compiler knowing it. This keeps the caller's stores before the
 * start and its loads after the end, so ordinary buffers work and need not be volatile. It adds no instruction: the
 * core does loads and stores in program order. */
static inline void fv_job_sync_buffers(void)
{
    __asm__ volatile("" ::: "memory");
}

/* Caller exclusively manages the engine and buffers until wait returns done.
 * A timeout leaves the hardware running. */
static inline fv_job_result fv_job_submit(fv_job_engine engine, uint32_t src_a, uint32_t src_b,
                                           uint32_t destination, uint32_t count)
{
    uint32_t base = fv_job_base(engine);
    if (!base || !count || count > 1024 || ((src_a | src_b | destination) & 3))
        return FV_JOB_INVALID;
    if (REG32(base + JOB_STATUS) & JOB_BUSY)
        return FV_JOB_BUSY;
    REG32(base + JOB_SRC_A) = src_a;
    if (engine == FV_JOB_DOT4)
        REG32(base + JOB_SRC_B) = src_b;
    REG32(base + JOB_DST) = destination;
    REG32(base + JOB_COUNT) = count;
    fv_job_sync_buffers();
    REG32(base + JOB_CONTROL) = JOB_START;
    return FV_JOB_OK;
}

static inline fv_job_result fv_job_wait(fv_job_engine engine, uint32_t max_polls,
                                         fv_job_observation *observed)
{
    uint32_t base = fv_job_base(engine);
    if (!base || !observed)
        return FV_JOB_INVALID;
    *observed = (fv_job_observation){0};
    for (uint32_t i = 0; i < max_polls; ++i) {
        uint32_t status = REG32(base + JOB_STATUS);
        if (status & JOB_DONE) {
            fv_job_sync_buffers();
            observed->status = status;
            observed->progress = REG32(base + JOB_PROGRESS);
            observed->fault_address = REG32(base + JOB_FAULT_ADDR);
            return status & JOB_ERROR ? FV_JOB_ERROR : FV_JOB_OK;
        }
        observed->status = status;
        if (!(status & JOB_BUSY))
            return FV_JOB_IDLE;
    }
    return FV_JOB_TIMEOUT;
}

static inline fv_job_result fv_job_clear(fv_job_engine engine)
{
    uint32_t base = fv_job_base(engine);
    if (!base)
        return FV_JOB_INVALID;
    if (REG32(base + JOB_STATUS) & JOB_BUSY)
        return FV_JOB_BUSY;
    REG32(base + JOB_CONTROL) = JOB_CLEAR;
    return FV_JOB_OK;
}
#endif
