#include "fault_nn.h"
#include "mmio.h"
#ifdef FAULT_NN_V1_PACKED
#include "fault_v_isa.h"
#endif

enum { DOT, DENSE, CONV };

typedef struct {
    unsigned kind, frames, channels, taps, filters, stride, causal, count;
    int32_t dot_expected;
    int8_t expected[30];
} bench_case;

#include "bench_vectors.h"

static int8_t output[30];

int main(void)
{
#ifdef FAULT_NN_V1_PACKED
    if (!check_sdk_isa())
        return 4;
#endif
    for (unsigned i = 0; i < sizeof(cases) / sizeof(cases[0]); ++i) {
        const bench_case *item = &cases[i];
        fv_nn_i8 x = {input_values, item->frames * item->channels};
        fv_nn_i8 w = {weights, item->taps * item->channels * item->filters};
        fv_nn_output_i8 y = {output, item->count};
        int32_t dot = 0;
        fv_nn_status result;

        REG32(GPIO_OUT) = 1;
        switch (item->kind) {
        case DOT:
            result = fv_nn_dot(x, w, bias[0], &dot);
            break;
        case DENSE:
            result = fv_nn_dense(x, w, bias, item->filters, q, output);
            break;
        default:
            result = fv_nn_conv1d(x, item->channels, w, item->taps, bias, item->filters,
                                  item->stride, item->causal ? FV_NN_CAUSAL : FV_NN_VALID, q, y);
            break;
        }
        REG32(GPIO_OUT) = 2;

        if (result != FV_NN_OK || (item->kind == DOT && dot != item->dot_expected))
            return 2;
        for (unsigned j = 0; j < item->count; ++j)
            if (output[j] != item->expected[j])
                return 3;
    }
    REG32(GPIO_OUT) = 6;
    REG32(UART_DATA) = 'B';
    return 1;
}
