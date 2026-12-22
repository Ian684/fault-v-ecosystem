#include "fault_nn_v1.h"
#include "fault_v_isa.h"
#include "mmio.h"

typedef uint32_t __attribute__((may_alias)) lane_word;

/* GCC knows nothing about the value any more, so all accesses use this register and an offset. */
#define ONE_REGISTER(address) __asm__("" : "+r"(address))

/* Up to four INT8 lanes in one register, missing lanes zero. */
static uint32_t pack(const int8_t *lanes, size_t count)
{
    uint32_t word = 0;
    while (count--)
        word = word << 8 | (uint8_t)lanes[count];
    return word;
}

int32_t fv_nn_v1_products(const int8_t *left, const int8_t *right, size_t lanes)
{
    /* A word is loaded only when all four of its bytes belong to the operand. */
    uint32_t sum = 0;
    size_t count = -(uintptr_t)right & 3;
    if (count > lanes)
        count = lanes;
    if (count) {
        sum = (uint32_t)fv_isa_dot4(pack(left, count), pack(right, count));
        left += count;
        right += count;
        lanes -= count;
    }
    const lane_word *y = (const lane_word *)right;
    unsigned skew = (uintptr_t)left & 3;
    size_t words = lanes / 4;
    if (!skew) {
        const lane_word *x = (const lane_word *)left;
        for (count = words / 4; count; --count, x += 4, y += 4) {
            sum = fv_isa_dot4acc(sum, x[0], y[0]);
            sum = fv_isa_dot4acc(sum, x[1], y[1]);
            sum = fv_isa_dot4acc(sum, x[2], y[2]);
            sum = fv_isa_dot4acc(sum, x[3], y[3]);
        }
        for (count = words & 3; count; --count)
            sum = fv_isa_dot4acc(sum, *x++, *y++);
    } else if (words) {
        /* A word of the left operand is the end of one aligned word and the start of the next. */
        size_t lead = 4 - skew;
        const lane_word *x = (const lane_word *)(left + lead);
        uint32_t held = pack(left, lead);
        words = (lanes - lead) / 4;
        for (count = words; count; --count) {
            uint32_t next = *x++;
            sum = fv_isa_dot4acc(sum, held | next << 8 * lead, *y++);
            held = next >> 8 * skew;
        }
    }
    for (size_t i = 4 * words; i < lanes; i += count) {
        count = lanes - i < 4 ? lanes - i : 4;
        sum = fv_isa_dot4acc(sum, pack(left + i, count), pack(right + i, count));
    }
    return (int32_t)sum;
}

static inline int8_t finish(int32_t sum, int32_t bias, uint32_t quant, int32_t lower)
{
    int32_t value = fv_isa_rqnt8((uint32_t)fv_isa_addsat((uint32_t)sum, (uint32_t)bias), quant);
    if (value < lower) {
        value = lower;
        __asm__("" : "+r"(value));      /* a branch around one move, not a move on every path */
    }
    return (int8_t)value;
}

/* The filters from `bias` on. Not inline: the engine's loop then needs no saved registers. */
static __attribute__((noinline)) void on_cpu(const fv_nn_v1_layer *layer, const int8_t *window, const int32_t *bias,
                                             int8_t *output)
{
    size_t lanes = layer->lanes;
    const int8_t *row = layer->weights + fv_isa_mul16((uint32_t)(bias - layer->bias), (uint32_t)lanes);
    for (const int32_t *end = layer->bias + layer->filters; bias != end; ++bias, row += lanes)
        *output++ = finish(fv_nn_v1_products(window, row, lanes), *bias, layer->quant, layer->lower);
}

static volatile int32_t total;      /* the engine's result; the CPU may not touch it while a job runs */

static inline void start(uint32_t engine, const int8_t *row)
{
    REG32(engine + JOB_SRC_B) = (uint32_t)(uintptr_t)row;
    REG32(engine + JOB_CONTROL) = JOB_START;
}

/* Waits for the job. Zero: the engine refused it, for an operand outside SRAM or one that the DMA owns. */
static inline int completed(uint32_t engine)
{
    uint32_t status;
    while ((status = REG32(engine + JOB_STATUS)) != JOB_DONE)
        if (status != JOB_BUSY)
            return 0;
    return 1;
}

void fv_nn_v1_run(const fv_nn_v1_layer *layer, const int8_t *window, int8_t *output)
{
    const int8_t *row = layer->weights;
    const int32_t *bias = layer->bias;
    size_t lanes = layer->lanes;
    uint32_t engine = ACC_BASE;
    ONE_REGISTER(engine);
    if (!(((uintptr_t)window | (uintptr_t)row | lanes) & 3) && lanes <= 4096 && !(REG32(engine + JOB_STATUS) & JOB_BUSY)) {
        const int32_t *const last = bias + layer->filters - 1;
        uint32_t quant = layer->quant;
        int32_t lower = layer->lower;
        REG32(engine + JOB_SRC_A) = (uint32_t)(uintptr_t)window;
        REG32(engine + JOB_DST) = (uint32_t)(uintptr_t)&total;
        REG32(engine + JOB_COUNT) = lanes / 4;
        start(engine, row);
        for (; bias != last; ++bias) {
            ONE_REGISTER(engine);
            row += lanes;
            if (!completed(engine))
                goto refused;
            int32_t sum = total;
            start(engine, row);         /* the engine sums this filter while the CPU finishes the one before */
            *output++ = finish(sum, *bias, quant, lower);
        }
        if (completed(engine)) {
            *output = finish(total, *bias, quant, lower);
            return;
        }
    }
refused:
    on_cpu(layer, window, bias, output);
}

/* Subtraction on uintptr_t avoids comparing pointers to unrelated objects. */
static int overlaps(const void *left, size_t left_size, const void *right, size_t right_size)
{
    uintptr_t a = (uintptr_t)left;
    uintptr_t b = (uintptr_t)right;
    return a <= b ? b - a < left_size : a - b < right_size;
}

fv_nn_status fv_nn_v1_filters(const fv_nn_v1_layer *layer, fv_nn_i8 window, fv_nn_output_i8 output)
{
    if (!layer || (uintptr_t)layer % _Alignof(fv_nn_v1_layer) || !window.data || !output.data || !layer->weights
            || !layer->bias || (uintptr_t)layer->bias % _Alignof(int32_t)
            || layer->lanes - 1 >= INT16_MAX || layer->filters - 1 >= INT16_MAX || layer->quant >> 29
            || window.length != layer->lanes || output.length != layer->filters)
        return FV_NN_INVALID;
    size_t weights = (size_t)fv_isa_mul16((uint32_t)layer->lanes, (uint32_t)layer->filters);
    if (overlaps(window.data, window.length, output.data, output.length)
            || overlaps(layer->weights, weights, output.data, output.length)
            || overlaps(layer->bias, layer->filters * sizeof(*layer->bias), output.data, output.length)
            || overlaps(layer, sizeof(*layer), output.data, output.length))
        return FV_NN_ALIAS;
    fv_nn_v1_run(layer, window.data, output.data);
    return FV_NN_OK;
}
