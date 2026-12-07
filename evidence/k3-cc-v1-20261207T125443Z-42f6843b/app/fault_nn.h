#ifndef FAULT_NN_H
#define FAULT_NN_H

#include <stddef.h>
#include <stdint.h>

typedef enum {
    FV_NN_OK,
    FV_NN_INVALID,
    FV_NN_ALIAS,
} fv_nn_status;

/* Contiguous INT8 views. Callers retain ownership for the duration of the call. */
typedef struct {
    const int8_t *data;
    size_t length;
} fv_nn_i8;

typedef struct {
    int8_t *data;
    size_t length;
} fv_nn_output_i8;

typedef struct {
    const int32_t *data;
    size_t length;
} fv_nn_i32;

typedef struct {
    int32_t *data;
    size_t length;
} fv_nn_output_i32;

typedef enum {
    FV_NN_ADD,
    FV_NN_SUB,
} fv_nn_binary_op;

typedef enum {
    FV_NN_VALID,
    FV_NN_CAUSAL,
} fv_nn_padding;

typedef enum {
    FV_NN_MAX_POOL,
    FV_NN_AVG_POOL,
} fv_nn_pool_kind;

typedef struct {
    fv_nn_output_i8 history;
    size_t channels;
    size_t cursor;
} fv_nn_stream;

/* Fault-V 1.0 RQNT8: signed multiplier, shift 0..31, ties away from zero. */
typedef struct {
    int16_t multiplier;
    uint8_t shift;
    int8_t zero_point;
} fv_nn_q8;

typedef enum {
    FV_NN_REGION_HOST,
    FV_NN_REGION_DMEM,
    FV_NN_REGION_SCRATCH,
    FV_NN_REGION_READ_ONLY,
} fv_nn_region;

typedef struct {
    const int8_t *data;
    size_t bytes;
    size_t rows;
    size_t columns;
    size_t row_stride;
    size_t column_stride;
    int8_t zero_point;
    fv_nn_region region;
} fv_nn_tensor_i8;

typedef struct {
    int32_t *data;
    size_t bytes;
    fv_nn_region region;
    uint32_t owner;
} fv_nn_workspace_i32;

/* Borrowed inputs remain owned by the caller. Writes require a matching nonzero
 * workspace owner. Strides and capacity are in bytes. One result per row. */
fv_nn_status fv_nn_tensor_dot_rows(const fv_nn_tensor_i8 *left, const fv_nn_tensor_i8 *right,
                                  int32_t bias, const fv_nn_workspace_i32 *output, uint32_t owner);

/* Signed, symmetric INT8 inputs. Saturate once after summing products and bias. */
fv_nn_status fv_nn_dot(fv_nn_i8 left, fv_nn_i8 right, int32_t bias, int32_t *output);

/* Row-major weights with one input-length row per output. Bias is required. */
fv_nn_status fv_nn_dense(fv_nn_i8 input, fv_nn_i8 weights, const int32_t *bias,
                         size_t outputs, fv_nn_q8 quant, int8_t *output);

/* Batched dense. Input and output are row-major with weights stored [filter][feature]. */
fv_nn_status fv_nn_matmul(fv_nn_i8 input, size_t features, fv_nn_i8 weights,
                          const int32_t *bias, fv_nn_q8 quant, fv_nn_output_i8 output);

fv_nn_status fv_nn_requantize(int32_t input, fv_nn_q8 quant, int8_t *output);
fv_nn_status fv_nn_argmax(fv_nn_i8 input, size_t *index);

fv_nn_status fv_nn_binary(fv_nn_i8 left, fv_nn_i8 right, fv_nn_binary_op op, fv_nn_output_i8 output);
fv_nn_status fv_nn_clamp(fv_nn_i8 input, int8_t lower, int8_t upper, fv_nn_output_i8 output);
fv_nn_status fv_nn_binary_i32(fv_nn_i32 left, fv_nn_i32 right, fv_nn_binary_op op,
                             fv_nn_output_i32 output);
fv_nn_status fv_nn_clamp_i32(fv_nn_i32 input, int32_t lower, int32_t upper, fv_nn_output_i32 output);
fv_nn_status fv_nn_argmax_i32(fv_nn_i32 input, size_t *index);

/* Time-major input and output. Weights are [output_channel][tap][input_channel].
 * Dilation is fixed at one. Causal padding supplies zero for missing samples. */
fv_nn_status fv_nn_conv1d(fv_nn_i8 input, size_t channels, fv_nn_i8 weights, size_t taps,
                          const int32_t *bias, size_t filters, size_t stride, fv_nn_padding padding,
                          fv_nn_q8 quant, fv_nn_output_i8 output);

/* One-dimensional valid windows. Average rounds ties away from zero. */
fv_nn_status fv_nn_pool(fv_nn_i8 input, size_t window, size_t stride, fv_nn_pool_kind kind,
                        fv_nn_output_i8 output);

/* Caller reserves taps * channels bytes. Reinitialize to reset zero history. */
fv_nn_status fv_nn_stream_init(fv_nn_stream *stream, fv_nn_output_i8 history, size_t channels);

/* Software causal Conv1D, stride one. One time-major frame and one output per filter. */
fv_nn_status fv_nn_stream_push(fv_nn_stream *stream, fv_nn_i8 frame, fv_nn_i8 weights,
                               const int32_t *bias, fv_nn_q8 quant, fv_nn_output_i8 output);

#endif
