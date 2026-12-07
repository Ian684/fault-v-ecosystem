#ifndef FAULT_NN_DMA_H
#define FAULT_NN_DMA_H

#include "fault_nn.h"
#include "fault_v_job.h"

/* The caller owns DMA and both buffers until it observes completion. After a
 * timeout it must drain DMA before using the staging buffer or starting work. */
static inline fv_job_result fv_nn_stage_dot_input_v1(uint32_t source, uint32_t staging,
                                                      uint32_t bytes, uint32_t polls)
{
    if (!bytes || bytes > 4096 || bytes > SCRATCH_SIZE || (bytes & 3) || !polls
            || source < DMEM_BASE || bytes > DMEM_SIZE - 1024 || source - DMEM_BASE > DMEM_SIZE - 1024 - bytes
            || staging < SCRATCH_BASE || staging - SCRATCH_BASE > SCRATCH_SIZE - bytes)
        return FV_JOB_INVALID;
    fv_job_result status = fv_job_submit(FV_JOB_DMA, source, 0, staging, bytes / 4);
    if (status != FV_JOB_OK)
        return status;
    fv_job_observation observed;
    status = fv_job_wait(FV_JOB_DMA, polls, &observed);
    if (status == FV_JOB_OK && observed.progress != bytes / 4)
        return FV_JOB_ERROR;
    return status;
}

/* Stage a word-aligned signed INT8 input and compute the exact scalar dot.
 * The caller checks the return code before consuming the result. */
static inline fv_job_result fv_nn_dot_dma_v1(fv_nn_i8 left, fv_nn_i8 right, int32_t bias,
                                             uint32_t staging, uint32_t polls, int32_t *output)
{
    if (!left.data || !right.data || !output || left.length != right.length
            || !left.length || left.length > SCRATCH_SIZE || (uintptr_t)output % _Alignof(int32_t))
        return FV_JOB_INVALID;
    uintptr_t rhs = (uintptr_t)right.data;
    uintptr_t result = (uintptr_t)output;
    uintptr_t lhs = (uintptr_t)left.data;
#if UINTPTR_MAX > UINT32_MAX
    if (lhs > UINT32_MAX)
        return FV_JOB_INVALID;
#endif
    if ((rhs >= staging ? rhs - staging < left.length : staging - rhs < right.length)
            || (result >= staging ? result - staging < left.length : staging - result < sizeof(*output))
            || (result >= lhs ? result - lhs < left.length : lhs - result < sizeof(*output))
            || (result >= rhs ? result - rhs < right.length : rhs - result < sizeof(*output)))
        return FV_JOB_INVALID;
    fv_job_result status = fv_nn_stage_dot_input_v1((uint32_t)lhs, staging, (uint32_t)left.length, polls);
    if (status != FV_JOB_OK)
        return status;
    fv_nn_i8 staged = {(const int8_t *)(uintptr_t)staging, left.length};
    return fv_nn_dot(staged, right, bias, output) == FV_NN_OK ? FV_JOB_OK : FV_JOB_INVALID;
}
#endif
