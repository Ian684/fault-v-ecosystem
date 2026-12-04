#include "fault_nn.h"
#include "mmio.h"

fv_nn_status fv_model_run(const int8_t *features, int64_t *output, size_t capacity);
static const int8_t inputs[1][4] = {
    {127, -128, 1, -1}
};
static const int32_t expected[1][8] = {
    {127, -128, 64, -64, -130, -127, 508, 2}
};

int main(void)
{
    int64_t values[8];
    for (size_t row = 0; row < 1; ++row) {
        REG32(GPIO_OUT) = 1;
        fv_nn_status status = fv_model_run(inputs[row], values, 8);
        REG32(GPIO_OUT) = 2;
        if (status != FV_NN_OK)
            return 2;
        for (size_t i = 0; i < 8; ++i)
            if (values[i] != expected[row][i])
                return 3;
    }
    REG32(GPIO_OUT) = 7;
    REG32(UART_DATA) = 'C';
    return 1;
}
