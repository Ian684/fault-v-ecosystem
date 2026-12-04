#include "fault_nn.h"

static int32_t requantize_even(int32_t value, unsigned shift)
{
    uint32_t magnitude = value < 0 ? 0u - (uint32_t)value : (uint32_t)value;
    uint32_t rounded = magnitude >> shift;
    if (shift) {
        uint32_t half = 1u << (shift - 1);
        uint32_t remainder = magnitude & ((half << 1) - 1);
        rounded += remainder > half || (remainder == half && (rounded & 1u));
    }
    int32_t result = value < 0 ? -(int32_t)rounded : (int32_t)rounded;
    return result < -128 ? -128 : (result > 127 ? 127 : result);
}

static const int8_t tensor_1[] = {127, 0, 0, 0, 0, 127, 0, 0, 0, 0, 127, 0, 0, 0, 0, 127};
static const int8_t tensor_2[] = {2, 1, -3, 1, -1, 1, 2, 0, 4, 0, 1, 1};

fv_nn_status fv_model_run(const int8_t *features, int64_t *output, size_t capacity)
{
    if (!features || !output || capacity != 8)
        return FV_NN_INVALID;
    int32_t workspace[8];
    int32_t *const tensor_6 = workspace + 0;
    for (size_t i = 0; i < 4; ++i) {
        if (fv_nn_dot((fv_nn_i8){features, 4},
                      (fv_nn_i8){tensor_1 + i * 4, 4}, 0, &tensor_6[i]))
            return FV_NN_INVALID;
        tensor_6[i] = requantize_even(tensor_6[i], 1);
    }
    int32_t *const tensor_7 = workspace + 4;
    for (size_t i = 0; i < 3; ++i) {
        int32_t sum = 0;
        for (size_t j = 0; j < 4; ++j)
            sum += tensor_6[j] * tensor_2[i * 4 + j];
        tensor_7[i] = sum;
    }
    int32_t *const tensor_8 = workspace + 7;
    size_t tensor_8_index;
    if (fv_nn_argmax_i32((fv_nn_i32){tensor_7, 3}, &tensor_8_index))
        return FV_NN_INVALID;
    tensor_8[0] = (int32_t)tensor_8_index;
    for (size_t i = 0; i < 4; ++i)
        output[0 + i] = tensor_6[i];
    for (size_t i = 0; i < 3; ++i)
        output[4 + i] = tensor_7[i];
    for (size_t i = 0; i < 1; ++i)
        output[7 + i] = tensor_8[i];
    return FV_NN_OK;
}
