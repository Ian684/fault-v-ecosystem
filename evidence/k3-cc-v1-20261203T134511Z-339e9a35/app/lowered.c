#include "fault_nn.h"

static const int8_t tensor_1[] = {50, -3, -6, -17, -36, -18, 22, 1, -66, -72, 56, -19, -62, 53, 51, -14, 6, -29, -25, -65, 53, 59, 25, -21, -5, -40, 17, -44, -65, 62, 19, -28, 7, 9, -9, 18, -32, -62, -89, -7, 27, 70, -37, 5, 36, -64, -15, 86, -48, -39, 20, 9, 28, 76, 50, 10, -45, -49, -57, 13, -86, -4, -35, -12, 40, 22, -52, 17, -5, -29, 12, -36, -34, -21, 38, -63, -97, 27, 51, -37, -42, -26, -46, 57, 26, 8, 37, 22, -101, 9, -25, -62, -5, -6, -12, -18, -65, -29, -2, -5, -15, 33, 28, 3, -18, 82, -88, -11, 59, -64, -75, 93, 11, 6, -6, -12, -15, -12, -48, 10, 41, 60, -18, 9, 35, -64, -1, 85, 26, -31, 27, 33, -1, 2, -80, -14, 22, -36, -23, 49, -127, -22, -6, 8, 0, -38, 19, -34, 58, 54, -29, -18, -21, -16, -4, 21, -31, 39, -7, 3};
static const int32_t tensor_2[] = {-25, -12, 41, 14, -3, 25, -30, -57, -4, 2};
static const int32_t tensor_3[] = {-25, -12, 41, 14, -3, 25, -30, -57, -4, 2};
static const int32_t tensor_4[] = {-25, -12, 41, 14, -3, 25, -30, -57, -4, 2};
static const int32_t tensor_5[] = {-25, -10, 41, 15, -3, 28, -30, -55, -1, 4};

fv_nn_status fv_model_run(const int8_t *features, int64_t *output, size_t capacity)
{
    if (!features || !output || capacity != 11)
        return FV_NN_INVALID;
    int32_t workspace[51];
    int32_t *const tensor_6 = workspace + 0;
    for (size_t i = 0; i < 10; ++i) {
        if (fv_nn_dot((fv_nn_i8){features, 16},
                      (fv_nn_i8){tensor_1 + i * 16, 16}, 0, &tensor_6[i]))
            return FV_NN_INVALID;
    }
    int32_t *const tensor_7 = workspace + 10;
    for (size_t i = 0; i < 10; ++i)
        tensor_7[i] = tensor_6[i] + tensor_2[i];
    int32_t *const tensor_8 = workspace + 20;
    for (size_t i = 0; i < 10; ++i)
        tensor_8[i] = tensor_7[i] + tensor_3[i];
    int32_t *const tensor_9 = workspace + 30;
    for (size_t i = 0; i < 10; ++i)
        tensor_9[i] = tensor_8[i] + tensor_4[i];
    int32_t *const tensor_10 = workspace + 40;
    for (size_t i = 0; i < 10; ++i)
        tensor_10[i] = tensor_9[i] + tensor_5[i];
    int32_t *const tensor_11 = workspace + 50;
    size_t tensor_11_index;
    if (fv_nn_argmax_i32((fv_nn_i32){tensor_10, 10}, &tensor_11_index))
        return FV_NN_INVALID;
    tensor_11[0] = (int32_t)tensor_11_index;
    for (size_t i = 0; i < 10; ++i)
        output[0 + i] = tensor_10[i];
    for (size_t i = 0; i < 1; ++i)
        output[10 + i] = tensor_11[i];
    return FV_NN_OK;
}
