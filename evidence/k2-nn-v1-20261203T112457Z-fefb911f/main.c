#include "fault_nn.h"
#include "mmio.h"

static const int8_t signal[] = {-3, 5, -8, 7};
static const int8_t weights[] = {2, -1, 1, 3, -1, 2, -2, 1};
static const int8_t taps[] = {2, -1};
static const int32_t bias[] = {1, -2};
static int8_t output[4];
static int8_t history[2];

int main(void)
{
    fv_nn_i8 input = {signal, 4};
    fv_nn_i8 dense_weights = {weights, 8};
    fv_nn_i8 conv_weights = {taps, 2};
    fv_nn_q8 quant = {1, 1, 0};
    int32_t dot;
    size_t index;
    if (fv_nn_dot(input, (fv_nn_i8){weights, 4}, bias[0], &dot) || dot != 3)
        return 2;
    if (fv_nn_dense(input, dense_weights, bias, 2, quant, output)
            || output[0] != 2 || output[1] != 17)
        return 2;
    if (fv_nn_argmax((fv_nn_i8){output, 2}, &index) || index != 1)
        return 2;
    if (fv_nn_conv1d(input, 1, conv_weights, 2, bias, 1, 1, FV_NN_CAUSAL,
                     quant, (fv_nn_output_i8){output, 4})
            || output[0] != 2 || output[1] != -5 || output[2] != 10 || output[3] != -11)
        return 2;
    if (fv_nn_pool(input, 2, 2, FV_NN_AVG_POOL, (fv_nn_output_i8){output, 2})
            || output[0] != 1 || output[1] != -1)
        return 2;
    fv_nn_stream stream;
    if (fv_nn_stream_init(&stream, (fv_nn_output_i8){history, 2}, 1))
        return 2;
    const int8_t expected[] = {2, -5, 10, -11};
    for (size_t i = 0; i < sizeof(expected); ++i) {
        if (fv_nn_stream_push(&stream, (fv_nn_i8){signal + i, 1}, conv_weights,
                              bias, quant, (fv_nn_output_i8){output, 1}) || output[0] != expected[i])
            return 2;
    }

    REG32(GPIO_OUT) = 6;
    REG32(UART_DATA) = 'N';
    return 1;
}
