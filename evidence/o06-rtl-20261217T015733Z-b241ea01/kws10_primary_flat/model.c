#include "fault_nn.h"

#include "mmio.h"
#define FV_NATIVE_STREAM_INPUT 1

static int8_t conv0_weight[512];
static int32_t conv0_bias[16];
#define conv1_weight ((int8_t *)SCRATCH_BASE)
static int32_t conv1_bias[24];
static int8_t conv2_weight[3072];
static int32_t conv2_bias[16];
static int8_t fc1_weight[8192];
static int32_t fc1_bias[16];
static int8_t fc2_weight[160];
static int32_t fc2_bias[10];

enum {
    WINDOW = 8192, STRIDE = 256, FRAMES = 32, CHANNELS = 16,
    HIDDEN = 16, CLASSES = 10, SCRATCH = 368,
    GAP = 0
};


typedef struct {
    const int8_t *weight;
    const int32_t *bias;
    size_t in, out, taps, stride;
    fv_nn_q8 quant;
} conv_layer;

static const conv_layer layers[3] = {
    { conv0_weight, conv0_bias, 1, 16, 32, 8, { 19166, 23, 0 } },
    { conv1_weight, conv1_bias, 16, 24, 8, 4, { 27291, 23, 0 } },
    { conv2_weight, conv2_bias, 24, 16, 8, 8, { 18896, 21, 0 } },
};
static const size_t ring_offsets[4] = { 0, 32, 160, 352 };
static const fv_nn_q8 hidden_quant = { 19604, 22, 0 };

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

static int8_t relu_requantize(int32_t sum, fv_nn_q8 quant)
{
    int8_t value = 0;
    fv_nn_requantize(sum, quant, &value);
    return value > 0 ? value : 0;
}

static void convolution(const conv_layer *layer, const int8_t *ring, size_t newest, int8_t *out)
{
    const int8_t *weight = layer->weight;
    const size_t total = layer->taps * layer->in;
    const size_t prefix = newest + 1 == layer->taps ? 0 : (newest + 1) * layer->in;
    const size_t tail = total - prefix;
    for (size_t filter = 0; filter < layer->out; ++filter) {
        int32_t sum = 0;
        fv_nn_dot((fv_nn_i8){ring + prefix, tail}, (fv_nn_i8){weight, tail}, layer->bias[filter], &sum);
        if (prefix)
            fv_nn_dot((fv_nn_i8){ring, prefix}, (fv_nn_i8){weight + tail, prefix}, sum, &sum);
        out[filter] = relu_requantize(sum, layer->quant);
        weight += total;
    }
}

/* A call starts at cold state. The caller owns non-overlapping input, scratch and outputs. */
#ifdef FV_NATIVE_STREAM_INPUT
int fv_native_read_sample(int8_t *);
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
    size_t cursor[4] = {0};
    size_t phase[3] = {0};
    int32_t partial[GAP ? CHANNELS : HIDDEN];
    for (size_t k = 0; k < (GAP ? CHANNELS : HIDDEN); ++k) partial[k] = 0;
    for (size_t i = 0; i < count; ++i) {
#ifdef FV_NATIVE_STREAM_INPUT
        if (!fv_native_read_sample(&scratch[cursor[0]]))
            return FV_NN_INVALID;
#else
        scratch[cursor[0]] = input[i];
#endif
        for (size_t j = 0; j < 3; ++j) {
            const conv_layer *layer = layers + j;
            size_t newest = cursor[j]++;
            if (cursor[j] == layer->taps)
                cursor[j] = 0;
            if (++phase[j] != layer->stride)
                break;
            phase[j] = 0;
            convolution(layer, scratch + ring_offsets[j], newest,
                        scratch + ring_offsets[j + 1] + cursor[j + 1] * layer->out);
            /* cursor[3] stays zero. Only frames in the requested suffix reach FC1.
             * Earlier samples still contribute to all causal histories. */
            if (j == 2 && i >= count - WINDOW) {
                const int8_t *frame = scratch + ring_offsets[3];
                if (GAP) {
                    for (size_t lane = 0; lane < CHANNELS; ++lane)
                        partial[lane] += frame[lane];
                } else {
                    size_t index = (i - (count - WINDOW)) / STRIDE;
                    for (size_t unit = 0; unit < HIDDEN; ++unit) {
                        const int8_t *row = fc1_weight + (unit * FRAMES + index) * CHANNELS;
                        for (size_t lane = 0; lane < CHANNELS; ++lane)
                            partial[unit] += frame[lane] * row[lane];
                    }
                }
            }
        }
    }
    int8_t hidden[HIDDEN];
    for (size_t unit = 0; unit < HIDDEN; ++unit) {
        int32_t sum = fc1_bias[unit];
        if (GAP) {
            for (size_t lane = 0; lane < CHANNELS; ++lane)
                sum += partial[lane] * fc1_weight[unit * CHANNELS + lane];
        } else {
            sum += partial[unit];
        }
        hidden[unit] = relu_requantize(sum, hidden_quant);
    }
    for (size_t j = 0; j < CLASSES; ++j) {
        fv_nn_status status = fv_nn_dot((fv_nn_i8){hidden, HIDDEN},
                                       (fv_nn_i8){fc2_weight + j * HIDDEN, HIDDEN}, fc2_bias[j], logits + j);
        if (status != FV_NN_OK)
            return status;
    }
    return fv_nn_argmax_i32((fv_nn_i32){logits, CLASSES}, prediction);
}
