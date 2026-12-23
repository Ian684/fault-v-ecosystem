#include "fault_os_job.h"

#ifndef FV_OS_TEST_POLICY
#define FV_OS_TEST_POLICY FV_OS_ROUND_ROBIN
#endif
#ifndef FV_OS_SPEECH_INPUTS
#define FV_OS_SPEECH_INPUTS 128
#endif
#ifndef FV_OS_BEARING_INPUTS
#define FV_OS_BEARING_INPUTS 128
#endif

enum { MODEL_COUNT = 2, MONITOR_DISPATCHES = 1024 };
typedef struct {
    const uint32_t (*inputs)[2];
    const uint32_t (*weights)[2];
    const int32_t *bias;
    const int32_t *expected;
    const uint8_t *best;
    unsigned samples, classes;
} model_spec;

#include "models.h"

typedef struct {
    unsigned frames, sample, class_index, best;
    uint32_t ticket;
    int32_t best_score;
} inference_state;

static fv_os runtime;
static fv_os_job_manager manager;
static inference_state state[MODEL_COUNT];
static unsigned monitor_dispatches;

static fv_os_action inference_step(fv_os *os, fv_os_id id, unsigned char *work)
{
    unsigned selected = work[0];
    const model_spec *model = models + selected;
    inference_state *current = state + selected;
    uint32_t destination = SCRATCH_BASE + 4 * selected;
    if (!current->ticket) {
        uint32_t input = (uint32_t)(uintptr_t)model->inputs[current->sample];
        uint32_t weights = (uint32_t)(uintptr_t)model->weights[current->class_index];
        fv_os_status submit = fv_os_job_submit(&manager, os, id, FV_JOB_DOT4, input, weights,
                                                destination, 2, &current->ticket);
        if (submit == FV_OS_BUSY)
            return FV_OS_YIELD;
        return submit == FV_OS_OK ? FV_OS_WAIT : FV_OS_FAIL;
    }
    fv_os_job_completion completion;
    if (fv_os_job_take(&manager, os, id, current->ticket, &completion) != FV_OS_OK
            || completion.hardware_result != FV_JOB_OK || completion.cancelled)
        return FV_OS_FAIL;
    current->ticket = 0;
    unsigned c = current->class_index;
    int32_t score = (int32_t)REG32(destination) + model->bias[c];
    if (score != model->expected[current->sample * model->classes + c])
        return FV_OS_FAIL;
    if (!c || score > current->best_score) {
        current->best = c;
        current->best_score = score;
    }
    if (++current->class_index == model->classes) {
        if (current->best != model->best[current->sample])
            return FV_OS_FAIL;
        current->class_index = 0;
        if (++current->sample == model->samples)
            current->sample = 0;
        if (!--current->frames)
            return FV_OS_FINISH;
    }
    return FV_OS_YIELD;
}

static fv_os_action monitor_step(fv_os *os, fv_os_id id, unsigned char *work)
{
    (void)os;
    (void)id;
    (void)work;
    return ++monitor_dispatches == MONITOR_DISPATCHES ? FV_OS_FINISH : FV_OS_YIELD;
}

/* Mode 0 and 1 use one model each. Mode 2 schedules both models and the non-AI monitor. */
static int run(unsigned mode)
{
    if (fv_os_reset(&runtime) != FV_OS_OK)
        return 0;
    fv_os_id ids[MODEL_COUNT + 1];
    unsigned first = mode == 1 ? 1 : 0;
    unsigned end = mode == 0 ? 1 : MODEL_COUNT;
    for (unsigned char index = (unsigned char)first; index < end; ++index) {
        state[index].frames = mode != 2 ? models[index].samples
                                       : index == 0 ? FV_OS_SPEECH_INPUTS : FV_OS_BEARING_INPUTS;
        state[index].sample = state[index].class_index = state[index].ticket = 0;
        if (fv_os_start(&runtime, inference_step, index, 4096, &index, sizeof(index), &ids[index]) != FV_OS_OK)
            return 0;
    }
    if (mode == 2) {
        monitor_dispatches = 0;
        if (fv_os_start(&runtime, monitor_step, 0, MONITOR_DISPATCHES, 0, 0, &ids[end]) != FV_OS_OK)
            return 0;
        ++end;
    }
    unsigned dispatches = 0;
    for (unsigned turn = 0; turn < 12000; ++turn) {
        fv_os_status job = fv_os_job_service(&manager, &runtime);
#ifdef FV_OS_TRACE_SCHEDULE
        unsigned ready = 0;
        if (mode == 2) {
            for (unsigned index = 0; index < end; ++index) {
                fv_os_state current;
                if (fv_os_get_state(&runtime, ids[index], &current) != FV_OS_OK)
                    return 0;
                if (current == FV_OS_READY)
                    ready |= 1u << index;
            }
        }
        fv_os_id selected;
        fv_os_status task = fv_os_dispatch(&runtime, &selected);
        if (mode == 2 && task == FV_OS_OK) {
            if (selected.slot >= end || ids[selected.slot].slot != selected.slot
                    || ids[selected.slot].generation != selected.generation || !(ready & (1u << selected.slot)))
                return 0;
            REG32(GPIO_OUT) = 8u | ready;
            REG32(GPIO_OUT) = 4u + selected.slot;
        }
#else
        fv_os_status task = fv_os_dispatch(&runtime, 0);
#endif
        if ((job != FV_OS_OK && job != FV_OS_EMPTY && job != FV_OS_BUSY)
                || (task != FV_OS_OK && task != FV_OS_EMPTY))
            return 0;
        if (task == FV_OS_OK)
            ++dispatches;
        if (task == FV_OS_EMPTY && job == FV_OS_EMPTY) {
            for (unsigned index = first; index < end; ++index) {
                fv_os_state current;
                if (fv_os_get_state(&runtime, ids[index], &current) != FV_OS_OK || current != FV_OS_DONE)
                    return 0;
            }
            return mode != 2 || (dispatches >= 1000 && monitor_dispatches == MONITOR_DISPATCHES);
        }
    }
    return 0;
}

int main(void)
{
    if (fv_os_init(&runtime, FV_OS_TEST_POLICY) != FV_OS_OK || fv_os_job_init(&manager) != FV_OS_OK
            || !run(0) || !run(1))
        return 2;
    REG32(GPIO_OUT) = 1;
    if (!run(2))
        return 4;
    REG32(GPIO_OUT) = 2;
    REG32(GPIO_OUT) = 7;
#if defined(FV_K4_FIFO)
    REG32(0x20002008u) = models[0].samples;
    REG32(0x20002008u) = models[1].samples;
    REG32(0x20002008u) = FV_OS_SPEECH_INPUTS;
    REG32(0x20002008u) = FV_OS_BEARING_INPUTS;
    REG32(0x20002008u) = monitor_dispatches;
#endif
    REG32(UART_DATA) = 'I';
    return 1;
}
