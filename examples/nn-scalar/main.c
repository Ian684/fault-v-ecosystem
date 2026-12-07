#include "fault_nn.h"
#include "mmio.h"
#ifdef FV_TEST_NN_DMA
#include "fault_nn_dma.h"
static uint32_t dma_left[] = {0x04030201u, 0x0403feffu};
static const int8_t dma_right[] = {1, 1, 1, 1, 1, 1, 1, 1};
static int32_t dma_result;
#endif

static const int8_t signal[] = {-3, 5, -8, 7};
static const int8_t weights[] = {2, -1, 1, 3, -1, 2, -2, 1};
static const int8_t taps[] = {2, -1};
static const int32_t bias[] = {1, -2};
static int8_t output[4];
static int8_t history[2];
static const int32_t full_range[] = {INT32_MAX, INT32_MIN};
static const int32_t offsets[] = {1, -1};
static int32_t wide_output[2];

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
    if (fv_nn_matmul(input, 2, (fv_nn_i8){weights, 4}, bias, quant, (fv_nn_output_i8){output, 4})
            || output[0] != -5 || output[1] != 5 || output[2] != -11 || output[3] != 6)
        return 2;
    fv_nn_i32 wide = {full_range, 2};
    fv_nn_output_i32 destination = {wide_output, 2};
    if (fv_nn_binary_i32(wide, (fv_nn_i32){offsets, 2}, FV_NN_ADD, destination)
            || wide_output[0] != INT32_MAX || wide_output[1] != INT32_MIN)
        return 2;
    if (fv_nn_clamp_i32(wide, 0, 127, destination)
            || wide_output[0] != 127 || wide_output[1] != 0
            || fv_nn_argmax_i32((fv_nn_i32){wide_output, 2}, &index) || index != 0)
        return 2;

    static const fv_nn_tensor_i8 left = {signal, sizeof(signal), 2, 2, 2, 1, -1, FV_NN_REGION_READ_ONLY};
    static const fv_nn_tensor_i8 right = {weights, sizeof(weights), 2, 2, 1, 2, 1, FV_NN_REGION_READ_ONLY};
    static const fv_nn_workspace_i32 workspace = {wide_output, sizeof(wide_output), FV_NN_REGION_DMEM, 7};
    /* Rows use different byte strides. The wrong owner must leave both results intact. */
    if (fv_nn_tensor_dot_rows(&left, &right, 1, &workspace, 7)
            || wide_output[0] != -1 || wide_output[1] != 31
            || fv_nn_tensor_dot_rows(&left, &right, 0, &workspace, 8) != FV_NN_INVALID
            || wide_output[0] != -1 || wide_output[1] != 31)
        return 2;

    REG32(GPIO_OUT) = 6;
#ifdef FV_TEST_NN_DMA
    fv_nn_i8 dma_input = {(const int8_t *)dma_left, sizeof(dma_left)};
    fv_nn_i8 dma_weights = {dma_right, sizeof(dma_right)};
    dma_result = -99;
    if (fv_nn_dot_dma_v1(dma_input, dma_weights, 1, SCRATCH_BASE + 1, 256, &dma_result) != FV_JOB_INVALID
            || fv_nn_dot_dma_v1(dma_input, dma_weights, 1, SCRATCH_BASE, 0, &dma_result) != FV_JOB_INVALID
            || dma_result != -99)
        return 3;
    REG32(GPIO_OUT) = 1;
    if (fv_nn_dot_dma_v1(dma_input, dma_weights, 1, SCRATCH_BASE, 256, &dma_result) != FV_JOB_OK
            || dma_result != 15 || fv_job_clear(FV_JOB_DMA) != FV_JOB_OK)
        return 4;
    REG32(GPIO_OUT) = 2;
    REG32(GPIO_OUT) = 6;
#endif
    REG32(UART_DATA) = 'N';
    return 1;
}
