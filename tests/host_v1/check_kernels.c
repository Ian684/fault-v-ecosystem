/* fault_nn_v1.c against the portable kernels of fault_nn.c, on random operands at every alignment.
 * usage: check_kernels VECTORS, the words recorded from RTL for the custom instructions. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "fault_nn_v1.h"
#include "fault_v_isa.h"
#include "mmio.h"

#define REQUIRE(condition) \
    do { \
        if (!(condition)) { \
            printf("line %d: %s\n", __LINE__, #condition); \
            exit(1); \
        } \
    } while (0)

enum { LANES = 4200, FILTERS = 9 };
static _Alignas(4) int8_t window[LANES + 4], weights[FILTERS * LANES + 4];
static int32_t bias[FILTERS + 1];
static int8_t output[FILTERS + 8], expected[FILTERS];
static uint32_t state = 2463534242u;

static uint32_t below(uint32_t limit)
{
    state ^= state << 13;
    state ^= state >> 17;
    state ^= state << 5;
    return state % limit;
}

static void fill(int8_t *lanes, size_t count)
{
    /* Full range, small values, or only the ends of the range. */
    unsigned kind = below(3);
    for (; count; --count)
        *lanes++ = (int8_t)(kind == 0 ? below(256) : kind == 1 ? below(7) - 3 : below(2) ? 127 : 128);
}

static void check_instructions(const char *path)
{
    FILE *vectors = fopen(path, "r");
    unsigned index, a, b, old, want, seen[12] = {0};
    REQUIRE(vectors);
    while (fscanf(vectors, "%u %x %x %x %x", &index, &a, &b, &old, &want) == 5) {
        REQUIRE(index < 12);
        ++seen[index];
        switch (index) {
        case 0: REQUIRE((uint32_t)fv_isa_dot4(a, b) == want); break;
        case 1: REQUIRE((uint32_t)fv_isa_mul16(a, b) == want); break;
        case 2: REQUIRE((uint32_t)fv_isa_addsat(a, b) == want); break;
        case 4: REQUIRE(fv_isa_dot4acc(old, a, b) == want); break;
        case 5: REQUIRE(fv_isa_mac16(old, a, b) == want); break;
        case 8: REQUIRE((uint32_t)fv_isa_rqnt8(a, b) == want); break;
        }
    }
    fclose(vectors);
    REQUIRE(seen[0] > 100 && seen[1] > 100 && seen[2] > 100 && seen[4] > 100 && seen[5] > 100 && seen[8] > 100);
}

static void check_products(void)
{
    /* Blocks of the exact size: the sanitizer sees a read behind an operand. */
    for (size_t lanes = 0; lanes < 75; ++lanes)
        for (unsigned skew = 0; skew < 16; ++skew) {
            size_t a = (skew & 3) + lanes, b = (skew >> 2) + lanes;
            int8_t *left = malloc(a + !a), *right = malloc(b + !b);
            REQUIRE(left && right);
            fill(left, a);
            fill(right, b);
            const int8_t *x = left + (skew & 3), *y = right + (skew >> 2);
            int32_t sum = 0;
            for (size_t i = 0; i < lanes; ++i)
                sum += x[i] * y[i];
            REQUIRE(fv_nn_v1_products(x, y, lanes) == sum);
            free(left);
            free(right);
        }
    memset(window, -128, sizeof window);
    REQUIRE(fv_nn_v1_products(window, window, LANES) == 16384 * LANES);
}

static void check_filters(void)
{
    static const int32_t ends[] = {INT32_MIN, INT32_MIN + 1000, -1, 0, INT32_MAX - 1000, INT32_MAX};
    unsigned engine_runs = 0, cpu_runs = 0, refused = 0, saturated = 0;
    for (unsigned round = 0; round < 6000; ++round) {
        size_t lanes = 1 + below(round % 50 ? 200 : LANES), filters = 1 + below(FILTERS);
        unsigned skew = 0;
        if (round % 3)
            lanes = (lanes + 3) & ~(size_t)3;
        else
            skew = below(16);
        int8_t *x = window + (skew & 3), *w = weights + (skew >> 2);
        fv_nn_q8 q = {(int16_t)below(65536), (uint8_t)below(32), (int8_t)below(256)};
        int8_t lower = (int8_t)(round & 1 ? 0 : below(4) ? 128 : below(256));
        fill(x, lanes);
        fill(w, lanes * filters);
        for (size_t f = 0; f < filters; ++f)
            bias[f] = below(4) ? (int32_t)below(200001) - 100000 : ends[below(6)];
        REQUIRE(fv_nn_dense((fv_nn_i8){x, lanes}, (fv_nn_i8){w, lanes * filters}, bias, filters, q, expected) == FV_NN_OK);
        for (size_t f = 0; f < filters; ++f) {
            saturated += expected[f] == 127 || expected[f] == -128;
            if (expected[f] < lower)
                expected[f] = lower;
        }
        fv_nn_v1_layer layer = {w, bias, lanes, filters, FV_NN_V1_QUANT(q.multiplier, q.shift, q.zero_point), lower};
        int eligible = !(((uintptr_t)x | (uintptr_t)w | lanes) & 3) && lanes <= 4096;
        host_jobs = 0;
        host_polls = below(4);
        host_refuse = below(4) ? 0 : 1 + below(FILTERS);
        int occupied = !below(8);
        host_occupy(occupied);
        memset(output, 0x55, sizeof output);
        REQUIRE(fv_nn_v1_filters(&layer, (fv_nn_i8){x, lanes}, (fv_nn_output_i8){output + 4, filters}) == FV_NN_OK);
        REQUIRE(!memcmp(output + 4, expected, filters));
        for (size_t i = 0; i < sizeof output; ++i)
            REQUIRE((i >= 4 && i < 4 + filters) || output[i] == 0x55);
        unsigned jobs = !eligible || occupied ? 0 : host_refuse && host_refuse < filters ? host_refuse : (unsigned)filters;
        REQUIRE(host_jobs == jobs);
        host_occupy(0);
        REQUIRE(host_idle());
        engine_runs += jobs == filters && !(host_refuse && host_refuse <= filters);
        refused += jobs && host_refuse && host_refuse <= filters;
        cpu_runs += !jobs;
    }
    host_refuse = 0;
    printf("engine %u, refused %u, cpu %u, outputs at an end of the range %u\n", engine_runs, refused, cpu_runs, saturated);
    REQUIRE(engine_runs > 1000 && refused > 300 && cpu_runs > 1000 && saturated > 1000);
}

static void check_refusals(void)
{
    const fv_nn_v1_layer good = {weights, bias, 32, 4, FV_NN_V1_QUANT(3, 9, -1), 0};
    static _Alignas(8) int8_t shared[256];
    fv_nn_i8 x = {window, 32};
    fv_nn_output_i8 y = {output, 4};
    fv_nn_v1_layer bad;
    host_jobs = 0;
    memset(output, 0x55, sizeof output);
#define REFUSES(result, layer, in, out) REQUIRE(fv_nn_v1_filters(layer, in, out) == (result))
#define REFUSES_FIELD(field, value) (bad = good, bad.field = (value), fv_nn_v1_filters(&bad, \
        (fv_nn_i8){window, bad.lanes}, (fv_nn_output_i8){output, bad.filters}))
    REFUSES(FV_NN_INVALID, NULL, x, y);
    REFUSES(FV_NN_INVALID, &good, ((fv_nn_i8){NULL, 32}), y);
    REFUSES(FV_NN_INVALID, &good, x, ((fv_nn_output_i8){NULL, 4}));
    REFUSES(FV_NN_INVALID, &good, ((fv_nn_i8){window, 28}), y);
    REFUSES(FV_NN_INVALID, &good, ((fv_nn_i8){window, 33}), y);
    REFUSES(FV_NN_INVALID, &good, x, ((fv_nn_output_i8){output, 3}));
    REFUSES(FV_NN_INVALID, &good, x, ((fv_nn_output_i8){output, 5}));
    REQUIRE(REFUSES_FIELD(weights, NULL) == FV_NN_INVALID);
    REQUIRE(REFUSES_FIELD(bias, NULL) == FV_NN_INVALID);
    REQUIRE(REFUSES_FIELD(bias, (const int32_t *)((const char *)bias + 2)) == FV_NN_INVALID);
    REQUIRE(REFUSES_FIELD(lanes, 0) == FV_NN_INVALID);
    REQUIRE(REFUSES_FIELD(lanes, 32768) == FV_NN_INVALID);
    REQUIRE(REFUSES_FIELD(filters, 0) == FV_NN_INVALID);
    REQUIRE(REFUSES_FIELD(filters, 32768) == FV_NN_INVALID);
    REQUIRE(REFUSES_FIELD(quant, 1u << 29) == FV_NN_INVALID);
    REFUSES(FV_NN_ALIAS, &good, x, ((fv_nn_output_i8){window + 31, 4}));
    REFUSES(FV_NN_ALIAS, &good, x, ((fv_nn_output_i8){weights + 127, 4}));
    REFUSES(FV_NN_ALIAS, &good, x, ((fv_nn_output_i8){(int8_t *)(bias + 4) - 1, 4}));
    REFUSES(FV_NN_ALIAS, &good, ((fv_nn_i8){output + 3, 32}), y);
    fv_nn_v1_layer *inside = (fv_nn_v1_layer *)(void *)shared;
    *inside = good;
    REFUSES(FV_NN_ALIAS, inside, x, ((fv_nn_output_i8){shared + sizeof good - 1, 4}));
    for (size_t i = 0; i < sizeof output; ++i)
        REQUIRE(output[i] == 0x55);
    REQUIRE(!host_jobs);
    /* Neighbours are fine. */
    REFUSES(FV_NN_OK, &good, x, ((fv_nn_output_i8){window + 32, 4}));
    REFUSES(FV_NN_OK, inside, x, ((fv_nn_output_i8){shared + sizeof good, 4}));
    REQUIRE(host_jobs == 8);
}

int main(int count, char **words)
{
    REQUIRE(count == 2);
    check_instructions(words[1]);
    check_products();
    check_filters();
    check_refusals();
    puts("equal");
    return 0;
}
