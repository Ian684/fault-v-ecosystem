#include "fault_nn.h"

static const int8_t tensor_1[] = {-29, -26, -1, 15, 5, 4, 3, -6, -28, 1, -127, 4, 48, -10, 5, 6, 30, 33, -7, -61, -52, 9, 5, 0, 16, -11, 11, -10, -52, -9, 0, -9, -22, -17, 9, 23, 4, 8, 9, 11, 1, 8, 16, 3, -30, 9, 11, 12};
static const int32_t tensor_2[] = {4, -5, 4};
static const int32_t tensor_3[] = {4, -5, 4};
static const int32_t tensor_4[] = {4, -5, 4};
static const int32_t tensor_5[] = {6, -4, 5};

fv_nn_status fv_model_run(const int8_t *features, int64_t *output, size_t capacity)
{
    if (!features || !output || capacity != 4)
        return FV_NN_INVALID;
    int32_t workspace[16];
    int32_t *const tensor_6 = workspace + 0;
    for (size_t i = 0; i < 3; ++i) {
        if (fv_nn_dot((fv_nn_i8){features, 16},
                      (fv_nn_i8){tensor_1 + i * 16, 16}, 0, &tensor_6[i]))
            return FV_NN_INVALID;
    }
    int32_t *const tensor_7 = workspace + 3;
    for (size_t i = 0; i < 3; ++i)
        tensor_7[i] = tensor_6[i] + tensor_2[i];
    int32_t *const tensor_8 = workspace + 6;
    for (size_t i = 0; i < 3; ++i)
        tensor_8[i] = tensor_7[i] + tensor_3[i];
    int32_t *const tensor_9 = workspace + 9;
    for (size_t i = 0; i < 3; ++i)
        tensor_9[i] = tensor_8[i] + tensor_4[i];
    int32_t *const tensor_10 = workspace + 12;
    for (size_t i = 0; i < 3; ++i)
        tensor_10[i] = tensor_9[i] + tensor_5[i];
    int32_t *const tensor_11 = workspace + 15;
    size_t tensor_11_index;
    if (fv_nn_argmax_i32((fv_nn_i32){tensor_10, 3}, &tensor_11_index))
        return FV_NN_INVALID;
    tensor_11[0] = (int32_t)tensor_11_index;
    for (size_t i = 0; i < 3; ++i)
        output[0 + i] = tensor_10[i];
    for (size_t i = 0; i < 1; ++i)
        output[3 + i] = tensor_11[i];
    return FV_NN_OK;
}
