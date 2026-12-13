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
@INIT@    for (size_t i = 0; i < count; ++i) {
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
@HEAD@    for (size_t j = 0; j < CLASSES; ++j) {
        fv_nn_status status = fv_nn_dot((fv_nn_i8){hidden, HIDDEN},
                                       (fv_nn_i8){fc2_weight + j * HIDDEN, HIDDEN}, fc2_bias[j], logits + j);
        if (status != FV_NN_OK)
            return status;
    }
    return fv_nn_argmax_i32((fv_nn_i32){logits, CLASSES}, prediction);
}
