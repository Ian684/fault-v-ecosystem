/* Fault-V 2.0 user firmware: Zmmul multiplies, a 1.0 custom DOT4 and the 2.0 stream I/O.
 * Input: word 0 = n (1..64), then n data words. For each data word x and a running key k it writes
 * x*k (MUL), the signed, unsigned and signed*unsigned high words (MULH, MULHU, MULHSU) and
 * DOT4(x, k); then a final word with the count of words written. Returns 1 for success.
 * The key schedule mixes in a constant table, which the linker places in DMEM (loaded over AXI). */
#include <stdint.h>
#include "fv2_target.h"
#include "fault_v_isa.h"

static const uint32_t salt[4] = {0x243f6a88u, 0x85a308d3u, 0x13198a2eu, 0x03707344u};
volatile uint32_t fv2_example_counter = 7u;

static uint32_t mulh(int32_t a, int32_t b) { return (uint32_t)(((int64_t)a * (int64_t)b) >> 32); }
static uint32_t mulhu(uint32_t a, uint32_t b) { return (uint32_t)(((uint64_t)a * (uint64_t)b) >> 32); }
static uint32_t mulhsu(int32_t a, uint32_t b) { return (uint32_t)(((int64_t)a * (int64_t)(uint64_t)b) >> 32); }

int main(void)
{
    uint32_t n = fv2_stream_read();
    if (n == 0 || n > 64)
        return 2;
    uint32_t key = 0x9e3779b1u, written = 0;
    for (uint32_t i = 0; i < n; i++) {
        uint32_t x = fv2_stream_read();
        fv2_stream_write(x * key);
        fv2_stream_write(mulh((int32_t)x, (int32_t)key));
        fv2_stream_write(mulhu(x, key));
        fv2_stream_write(mulhsu((int32_t)x, key));
        fv2_stream_write((uint32_t)fv_isa_dot4(x, key));
        written += 5;
        key = key * 0x01000193u + x + salt[i & 3u];
    }
    fv2_stream_write(written + fv2_example_counter - 6u);
    return 1;
}
