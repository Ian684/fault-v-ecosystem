#ifndef FAULT_NN_V1_H
#define FAULT_NN_V1_H

#include "fault_nn.h"

/* Fast kernels for the Fault-V 1.0 ASIC: custom instructions plus the DOT4 streaming engine.
 * The results are those of fault_nn.c, bit for bit. The caller owns the DOT4 engine during a call. */

/* RQNT8 parameter word: signed 16-bit multiplier, shift 0 to 31, signed 8-bit zero point. */
#define FV_NN_V1_QUANT(multiplier, shift, zero_point) \
    ((uint32_t)(uint16_t)(multiplier) | (uint32_t)(shift) << 16 | (uint32_t)(uint8_t)(zero_point) << 21)

/* Filters over one window of INT8 lanes: a dense layer, or one frame of a convolution. */
typedef struct {
    const int8_t *weights;      /* `filters` rows of `lanes` weights */
    const int32_t *bias;
    size_t lanes, filters;      /* 1 to 32,767 each */
    uint32_t quant;             /* FV_NN_V1_QUANT */
    int32_t lower;              /* smaller results become this: 0 is ReLU, INT8_MIN keeps every value */
} fv_nn_v1_layer;

/* Sum of the products of at most 65,536 INT8 lanes, at any alignment, on the CPU. */
int32_t fv_nn_v1_products(const int8_t *left, const int8_t *right, size_t lanes);

/* output[f] is bias[f] plus the products of the window and row f, saturated to INT32, requantized, and at least
 * `lower`. Word-aligned operands of at most 4,096 lanes in SRAM run on the engine, and the CPU finishes one filter
 * while the engine sums the next. Everything else, and what the engine refuses, runs on the CPU. */
fv_nn_status fv_nn_v1_filters(const fv_nn_v1_layer *layer, fv_nn_i8 window, fv_nn_output_i8 output);

/* The same without checks, for code whose shapes and buffers were checked before: the window has `lanes` lanes, and
 * the output has `filters` lanes and overlaps nothing. */
void fv_nn_v1_run(const fv_nn_v1_layer *layer, const int8_t *window, int8_t *output);

#endif
