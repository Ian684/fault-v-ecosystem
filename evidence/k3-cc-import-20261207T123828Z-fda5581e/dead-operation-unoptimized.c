#include "fault_nn.h"

static const int8_t tensor_1[] = {1, -2, -1, 2};
static const int32_t tensor_2[] = {0, 0};

fv_nn_status fv_model_run(const int8_t *features, int64_t *output, size_t capacity)
{
    if (!features || !output || capacity != 3)
        return FV_NN_INVALID;
    int32_t workspace[6];
    int32_t *const tensor_3 = workspace + 0;
    for (size_t i = 0; i < 2; ++i) {
        if (fv_nn_dot((fv_nn_i8){features, 2},
                      (fv_nn_i8){tensor_1 + i * 2, 2}, 0, &tensor_3[i]))
            return FV_NN_INVALID;
    }
    int32_t *const tensor_4 = workspace + 2;
    for (size_t i = 0; i < 2; ++i)
        tensor_4[i] = tensor_3[i] + tensor_2[i];
    int32_t *const tensor_5 = workspace + 0;
    size_t tensor_5_index;
    if (fv_nn_argmax_i32((fv_nn_i32){tensor_4, 2}, &tensor_5_index))
        return FV_NN_INVALID;
    tensor_5[0] = (int32_t)tensor_5_index;
    int32_t *const tensor_6 = workspace + 4;
    for (size_t i = 0; i < 2; ++i)
        tensor_6[i] = tensor_4[i] + tensor_2[i];
    for (size_t i = 0; i < 2; ++i)
        output[0 + i] = tensor_4[i];
    for (size_t i = 0; i < 1; ++i)
        output[2 + i] = tensor_5[i];
    return FV_NN_OK;
}
