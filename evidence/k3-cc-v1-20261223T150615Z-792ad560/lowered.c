#include "fault_nn.h"

static const int8_t tensor_1[] = {-29, -26, -1, 15, 5, 4, 3, -6, -28, 1, -127, 4, 48, -10, 5, 6, 30, 33, -7, -61, -52, 9, 5, 0, 16, -11, 11, -10, -52, -9, 0, -9, -22, -17, 9, 23, 4, 8, 9, 11, 1, 8, 16, 3, -30, 9, 11, 12};
static const int32_t tensor_2[] = {18, -19, 17};

fv_nn_status fv_model_run(const int8_t *features, int64_t *output, size_t capacity)
{
    if (!features || !output || capacity != 4)
        return FV_NN_INVALID;
    int32_t workspace[6];
    int32_t *const tensor_3 = workspace + 0;
    for (size_t i = 0; i < 3; ++i) {
        if (fv_nn_dot((fv_nn_i8){features, 16},
                      (fv_nn_i8){tensor_1 + i * 16, 16}, 0, &tensor_3[i]))
            return FV_NN_INVALID;
    }
    int32_t *const tensor_4 = workspace + 3;
    for (size_t i = 0; i < 3; ++i)
        tensor_4[i] = tensor_3[i] + tensor_2[i];
    int32_t *const tensor_5 = workspace + 0;
    size_t tensor_5_index;
    if (fv_nn_argmax_i32((fv_nn_i32){tensor_4, 3}, &tensor_5_index))
        return FV_NN_INVALID;
    tensor_5[0] = (int32_t)tensor_5_index;
    for (size_t i = 0; i < 3; ++i)
        output[0 + i] = tensor_4[i];
    for (size_t i = 0; i < 1; ++i)
        output[3 + i] = tensor_5[i];
    return FV_NN_OK;
}
