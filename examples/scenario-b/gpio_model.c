#include "fault_nn.h"
#include "mmio.h"
#include "scenario_input.h"

int fv_native_load_parameters(void);
fv_nn_status fv_native_run_stream(size_t, int8_t *, size_t, int32_t *, size_t, size_t *);

static unsigned phase;
static uint32_t crc;

static int read_byte(uint8_t *byte)
{
    unsigned value = 0;
    for (unsigned bit = 0; bit < 8; ++bit) {
        phase ^= 1;
        REG32(GPIO_OUT) = 8 | phase;
        unsigned polls = 256;
        unsigned input;
        do {
            if (!polls--)
                return 0;
            input = REG32(GPIO_IN);
        } while ((input >> 1) != phase);
        value |= (input & 1) << bit;
    }
    *byte = (uint8_t)value;
    crc ^= value;
    for (unsigned bit = 0; bit < 8; ++bit)
        crc = (crc >> 1) ^ (crc & 1 ? 0xedb88320u : 0);
    return 1;
}

int fv_native_read_block(uint8_t *target, size_t size)
{
    for (size_t i = 0; i < size; ++i)
        if (!read_byte(target + i))
            return 0;
    return 1;
}

int fv_native_read_sample(int8_t *sample)
{
    return read_byte((uint8_t *)sample);
}

int main(void)
{
    int32_t logits[CLASS_COUNT];
    size_t prediction;
    crc = ~0u;
    if (!fv_native_load_parameters() || ~crc != PARAMETER_CRC)
        return 2;
    crc = ~0u;
    REG32(GPIO_OUT) = 1;
    fv_nn_status status = fv_native_run_stream(INPUT_COUNT, (int8_t *)(SCRATCH_BASE + PARAMETER_SCRATCH),
                                             WORKSPACE_BYTES, logits, CLASS_COUNT, &prediction);
    REG32(GPIO_OUT) = 2;
    if (status != FV_NN_OK || ~crc != INPUT_CRC || prediction != EXPECTED_CLASS)
        return 3;
    for (size_t i = 0; i < CLASS_COUNT; ++i)
        if (logits[i] != expected_logits[i])
            return 4;
    for (size_t i = 0; i < CLASS_COUNT; ++i) {
        uint32_t word = (uint32_t)logits[i];
        for (unsigned lane = 0; lane < 4; ++lane)
            REG32(UART_DATA) = word >> (8 * lane) & 255u;
    }
    REG32(UART_DATA) = (uint32_t)prediction;
    REG32(GPIO_OUT) = 7;
    REG32(UART_DATA) = 'N';
    return 1;
}
