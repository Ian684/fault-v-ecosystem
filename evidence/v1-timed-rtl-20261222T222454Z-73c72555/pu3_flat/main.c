#include "fault_nn.h"
#include "mmio.h"
#include "scenario_input.h"

int fv_native_load_parameters(void);
fv_nn_status fv_native_run_stream(size_t, int8_t *, size_t, int32_t *, size_t, size_t *);

#if defined(FV_K4_FIFO)
static uint32_t input_word;
static unsigned remaining_bytes;
#elif !defined(FV_GPIO_FAST)
static unsigned phase;
#endif
static uint32_t crc;

#if defined(FV_GPIO_FAST)
/* The protocol and the CRC of read_byte below, with the eight bits of a byte in a row and four CRC bits at a time. */
int fv_native_read_block(uint8_t *target, size_t size)
{
    static const uint32_t steps[16] = {
        0x00000000, 0x1db71064, 0x3b6e20c8, 0x26d930ac, 0x76dc4190, 0x6b6b51f4, 0x4db26158, 0x5005713c,
        0xedb88320, 0xf00f9344, 0xd6d6a3e8, 0xcb61b38c, 0x9b64c2b0, 0x86d3d2d4, 0xa00ae278, 0xbdbdf21c};
    const uint32_t *step = steps;
    uint32_t sum = crc, pins = GPIO_OUT, one = 1, eight = 8, nine = 9;
    __asm__("" : "+r"(step), "+r"(pins), "+r"(one), "+r"(eight), "+r"(nine));   /* or GCC builds them for each bit */
    for (const uint8_t *end = target + size; target != end; ++target) {
        uint32_t value = 0, input;
        unsigned polls = 2047;
/* The answer to request 9 is 2 | data, and to request 8 it is the data. */
#define TAKE(bit, request, early) \
        for (REG32(pins) = (request); (input = REG32(pins + (GPIO_IN - GPIO_OUT))) early one;) \
            if (!--polls) \
                return 0; \
        value += input << (bit)
        TAKE(0, nine, <=); TAKE(1, eight, >); TAKE(2, nine, <=); TAKE(3, eight, >);
        TAKE(4, nine, <=); TAKE(5, eight, >); TAKE(6, nine, <=); TAKE(7, eight, >);
#undef TAKE
        value -= 2u << 0 | 2u << 2 | 2u << 4 | 2u << 6;
        sum ^= value;
        sum = sum >> 4 ^ step[sum & 15];
        sum = sum >> 4 ^ step[sum & 15];
        *target = (uint8_t)value;
    }
    crc = sum;
    return 1;
}
#else
static int read_byte(uint8_t *byte)
{
#if defined(FV_K4_FIFO)
    if (!remaining_bytes) {
        input_word = REG32(0x20002000u);
        remaining_bytes = 4;
    }
    unsigned value = input_word & 255u;
    input_word >>= 8;
    --remaining_bytes;
#else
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
#endif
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
#endif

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
#ifdef EXPECTED_CLASS
    if (status != FV_NN_OK || ~crc != INPUT_CRC || prediction != EXPECTED_CLASS)
        return 3;
    for (size_t i = 0; i < CLASS_COUNT; ++i)
        if (logits[i] != expected_logits[i])
            return 4;
#else
    if (status != FV_NN_OK || ~crc != INPUT_CRC)
        return 3;
#endif
    for (size_t i = 0; i < CLASS_COUNT; ++i) {
        uint32_t word = (uint32_t)logits[i];
#if defined(FV_K4_FIFO)
        REG32(0x20002008u) = word;
#else
        for (unsigned lane = 0; lane < 4; ++lane)
            REG32(UART_DATA) = word >> (8 * lane) & 255u;
#endif
    }
#if defined(FV_K4_FIFO)
    REG32(0x20002008u) = (uint32_t)prediction;
    REG32(0x20002008u) = 'N';
#else
    REG32(UART_DATA) = (uint32_t)prediction;
    REG32(GPIO_OUT) = 7;
    REG32(UART_DATA) = 'N';
#endif
    return 1;
}
