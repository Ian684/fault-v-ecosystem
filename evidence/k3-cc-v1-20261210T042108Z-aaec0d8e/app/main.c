#include "fault_nn.h"
#include "mmio.h"

fv_nn_status fv_model_run(const int8_t *features, int64_t *output, size_t capacity);
static const int8_t inputs[2][16] = {
    {0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0},
    {47, 4, -28, -109, 14, -42, -111, -60, 125, -37, -59, 120, -53, 42, -113, -55}
};
static const int32_t expected[2][11] = {
    {-100, -46, 164, 57, -12, 103, -120, -226, -13, 10, 2},
    {-8642, 4668, 7211, -2730, -7193, -28863, -11441, 2755, 23718, 10505, 8}
};

int main(void)
{
    int64_t values[11];
    for (size_t row = 0; row < 2; ++row) {
        REG32(GPIO_OUT) = 1;
        fv_nn_status status = fv_model_run(inputs[row], values, 11);
        REG32(GPIO_OUT) = 2;
        if (status != FV_NN_OK)
            return 2;
        for (size_t i = 0; i < 11; ++i)
            if (values[i] != expected[row][i])
                return 3;
    }
    REG32(GPIO_OUT) = 7;
    REG32(UART_DATA) = 'C';
    return 1;
}
