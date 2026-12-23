#include "fault_nn_v1.h"
#include "fault_v_isa.h"

#include "mmio.h"
#define FV_NATIVE_STREAM_INPUT 1

static _Alignas(4) int8_t conv0_weight[512];
static _Alignas(4) int32_t conv0_bias[16];
#define conv1_weight ((int8_t *)SCRATCH_BASE)
static _Alignas(4) int32_t conv1_bias[24];
static _Alignas(4) int8_t conv2_weight[3072];
static _Alignas(4) int32_t conv2_bias[16];
static _Alignas(4) int8_t fc1_weight[8192];
static _Alignas(4) int32_t fc1_bias[16];
static _Alignas(4) int8_t fc2_weight[160];
static _Alignas(4) int32_t fc2_bias[10];

enum {
    WINDOW = 8192, STRIDE = 256, FRAMES = 32, CHANNELS = 16,
    HIDDEN = 16, CLASSES = 10, SCRATCH = 1024,
    GAP = 0
};

enum { TAPS0 = 32, STRIDE0 = 8, LANES0 = 1, TAPS1 = 8, STRIDE1 = 4, LANES1 = 16, TAPS2 = 8, STRIDE2 = 8, LANES2 = 24, HOP = 8, RING1_AT = 64, RING2_AT = 320, FRAMES_AT = 512 };
#define HIDDEN_QUANT FV_NN_V1_QUANT(19604, 22, 0)
static const fv_nn_v1_layer layers[3] = {
    { conv0_weight, conv0_bias, 32, 16, FV_NN_V1_QUANT(19166, 23, 0), 0 },
    { conv1_weight, conv1_bias, 128, 24, FV_NN_V1_QUANT(27291, 23, 0), 0 },
    { conv2_weight, conv2_bias, 192, 16, FV_NN_V1_QUANT(18896, 21, 0), 0 },
};
static const fv_nn_v1_layer dense = { fc1_weight, fc1_bias, 512, 16, FV_NN_V1_QUANT(19604, 22, 0), 0 };

int fv_native_read_block(uint8_t *, size_t);
int fv_native_load_parameters(void)
{
    if (!fv_native_read_block((uint8_t *)conv0_weight, 512)) return 0;
    if (!fv_native_read_block((uint8_t *)conv0_bias, 64)) return 0;
    if (!fv_native_read_block((uint8_t *)conv1_weight, 3072)) return 0;
    if (!fv_native_read_block((uint8_t *)conv1_bias, 96)) return 0;
    if (!fv_native_read_block((uint8_t *)conv2_weight, 3072)) return 0;
    if (!fv_native_read_block((uint8_t *)conv2_bias, 64)) return 0;
    if (!fv_native_read_block((uint8_t *)fc1_weight, 8192)) return 0;
    if (!fv_native_read_block((uint8_t *)fc1_bias, 64)) return 0;
    if (!fv_native_read_block((uint8_t *)fc2_weight, 160)) return 0;
    if (!fv_native_read_block((uint8_t *)fc2_bias, 40)) return 0;
    return 1;
}

/* Rings 0 to 2 hold their frames twice, `taps` frames apart. The window of the last `taps` frames is then always one
 * aligned block, and the DOT4 engine sums each filter in a single job. */
typedef uint32_t __attribute__((may_alias)) frame_word;

static void repeat(int8_t *lanes, size_t count, size_t distance)
{
    if (!((count | distance | (uintptr_t)lanes) & 3)) {
        frame_word *word = (frame_word *)lanes;
        for (count /= 4, distance /= 4; count; --count, ++word)
            word[distance] = *word;
        return;
    }
    for (; count; --count, ++lanes)
        lanes[distance] = *lanes;
}

static int8_t relu(int32_t sum)
{
    int32_t value = fv_isa_rqnt8((uint32_t)sum, HIDDEN_QUANT);
    return (int8_t)(value > 0 ? value : 0);
}

/* A call starts at cold state. The caller owns non-overlapping input, scratch and outputs, and the DOT4 engine. */
#ifdef FV_NATIVE_STREAM_INPUT
fv_nn_status fv_native_run_stream(size_t count, int8_t *scratch, size_t capacity,
                                  int32_t *logits, size_t class_count, size_t *prediction)
#else
fv_nn_status fv_native_run(const int8_t *input, size_t count, int8_t *scratch, size_t capacity,
                           int32_t *logits, size_t class_count, size_t *prediction)
#endif
{
#ifndef FV_NATIVE_STREAM_INPUT
    if (!input)
        return FV_NN_INVALID;
#endif
    if (!scratch || !logits || !prediction || capacity < SCRATCH || class_count != CLASSES
            || count < WINDOW || count % STRIDE)
        return FV_NN_INVALID;
    for (size_t i = 0; i < SCRATCH; ++i)
        scratch[i] = 0;
    int8_t *const samples = scratch, *const first = scratch + RING1_AT, *const second = scratch + RING2_AT;
    int8_t *const frames = scratch + FRAMES_AT;
    /* Each slot is the byte offset of the next frame, which is also the oldest frame of the window. */
    size_t slot0 = 0, slot1 = 0, slot2 = 0, slot3 = 0;
    for (; count; count -= STRIDE) {
        for (size_t i = STRIDE2; i; --i) {
            for (size_t j = STRIDE1; j; --j) {
                for (size_t k = STRIDE0; k; k -= HOP) {
#ifdef FV_NATIVE_STREAM_INPUT
                    if (!fv_native_read_block((uint8_t *)samples + slot0, HOP))
                        return FV_NN_INVALID;
#else
                    for (size_t lane = 0; lane < HOP; ++lane)
                        samples[slot0 + lane] = *input++;
#endif
                    if (TAPS0 != STRIDE0)
                        repeat(samples + slot0, HOP, TAPS0);
                    slot0 += HOP;
                    if (slot0 == TAPS0)
                        slot0 = 0;
                }
                fv_nn_v1_run(&layers[0], samples + slot0, first + slot1);
                if (TAPS1 != STRIDE1)
                    repeat(first + slot1, LANES1, TAPS1 * LANES1);
                slot1 += LANES1;
                if (slot1 == TAPS1 * LANES1)
                    slot1 = 0;
            }
            fv_nn_v1_run(&layers[1], first + slot1, second + slot2);
            if (TAPS2 != STRIDE2)
                repeat(second + slot2, LANES2, TAPS2 * LANES2);
            slot2 += LANES2;
            if (slot2 == TAPS2 * LANES2)
                slot2 = 0;
        }
        fv_nn_v1_run(&layers[2], second + slot2, frames + slot3);
        slot3 += CHANNELS;
        if (slot3 == FRAMES * CHANNELS)
            slot3 = 0;
    }

    _Alignas(4) int8_t hidden[HIDDEN];
    if (GAP) {
        int32_t sums[CHANNELS];
        for (size_t lane = 0; lane < CHANNELS; ++lane) {
            int32_t total = 0;
            for (size_t frame = 0; frame < FRAMES; ++frame)
                total += frames[frame * CHANNELS + lane];
            sums[lane] = total;
        }
        const int8_t *weight = fc1_weight;
        for (size_t unit = 0; unit < HIDDEN; ++unit) {
            uint32_t sum = (uint32_t)fc1_bias[unit];
            for (size_t lane = 0; lane < CHANNELS; ++lane)
                sum = fv_isa_mac16(sum, (uint32_t)sums[lane], (uint32_t)(int32_t)*weight++);
            hidden[unit] = relu((int32_t)sum);
        }
    } else if (!slot3) {
        fv_nn_v1_run(&dense, frames, hidden);
    } else {
        /* The last window starts inside the ring: two blocks per hidden unit. */
        const int8_t *weight = fc1_weight;
        for (size_t unit = 0; unit < HIDDEN; ++unit, weight += FRAMES * CHANNELS) {
            size_t newer = FRAMES * CHANNELS - slot3;
            hidden[unit] = relu(fc1_bias[unit] + fv_nn_v1_products(frames + slot3, weight, newer)
                                + fv_nn_v1_products(frames, weight + newer, slot3));
        }
    }
    for (size_t j = 0; j < CLASSES; ++j)
        logits[j] = fc2_bias[j] + fv_nn_v1_products(hidden, fc2_weight + j * HIDDEN, HIDDEN);
    return fv_nn_argmax_i32((fv_nn_i32){logits, CLASSES}, prediction);
}
