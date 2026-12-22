# 0 "model.c"
# 0 "<built-in>"
# 0 "<command-line>"
# 1 "model.c"
# 1 "fault_nn_v1.h" 1



# 1 "fault_nn.h" 1



# 1 "/usr/lib/gcc/riscv64-unknown-elf/13.2.0/include/stddef.h" 1 3 4
# 145 "/usr/lib/gcc/riscv64-unknown-elf/13.2.0/include/stddef.h" 3 4

# 145 "/usr/lib/gcc/riscv64-unknown-elf/13.2.0/include/stddef.h" 3 4
typedef int ptrdiff_t;
# 214 "/usr/lib/gcc/riscv64-unknown-elf/13.2.0/include/stddef.h" 3 4
typedef unsigned int size_t;
# 329 "/usr/lib/gcc/riscv64-unknown-elf/13.2.0/include/stddef.h" 3 4
typedef int wchar_t;
# 425 "/usr/lib/gcc/riscv64-unknown-elf/13.2.0/include/stddef.h" 3 4
typedef struct {
  long long __max_align_ll __attribute__((__aligned__(__alignof__(long long))));
  long double __max_align_ld __attribute__((__aligned__(__alignof__(long double))));
# 436 "/usr/lib/gcc/riscv64-unknown-elf/13.2.0/include/stddef.h" 3 4
} max_align_t;
# 5 "fault_nn.h" 2
# 1 "/usr/lib/gcc/riscv64-unknown-elf/13.2.0/include/stdint.h" 1 3 4
# 34 "/usr/lib/gcc/riscv64-unknown-elf/13.2.0/include/stdint.h" 3 4
typedef signed char int8_t;


typedef short int int16_t;


typedef long int int32_t;


typedef long long int int64_t;


typedef unsigned char uint8_t;


typedef short unsigned int uint16_t;


typedef long unsigned int uint32_t;


typedef long long unsigned int uint64_t;




typedef signed char int_least8_t;
typedef short int int_least16_t;
typedef long int int_least32_t;
typedef long long int int_least64_t;
typedef unsigned char uint_least8_t;
typedef short unsigned int uint_least16_t;
typedef long unsigned int uint_least32_t;
typedef long long unsigned int uint_least64_t;



typedef int int_fast8_t;
typedef int int_fast16_t;
typedef int int_fast32_t;
typedef long long int int_fast64_t;
typedef unsigned int uint_fast8_t;
typedef unsigned int uint_fast16_t;
typedef unsigned int uint_fast32_t;
typedef long long unsigned int uint_fast64_t;




typedef int intptr_t;


typedef unsigned int uintptr_t;




typedef long long int intmax_t;
typedef long long unsigned int uintmax_t;
# 6 "fault_nn.h" 2


# 7 "fault_nn.h"
typedef enum {
    FV_NN_OK,
    FV_NN_INVALID,
    FV_NN_ALIAS,
} fv_nn_status;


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



fv_nn_status fv_nn_tensor_dot_rows(const fv_nn_tensor_i8 *left, const fv_nn_tensor_i8 *right,
                                  int32_t bias, const fv_nn_workspace_i32 *output, uint32_t owner);


fv_nn_status fv_nn_dot(fv_nn_i8 left, fv_nn_i8 right, int32_t bias, int32_t *output);


fv_nn_status fv_nn_dense(fv_nn_i8 input, fv_nn_i8 weights, const int32_t *bias,
                         size_t outputs, fv_nn_q8 quant, int8_t *output);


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



fv_nn_status fv_nn_conv1d(fv_nn_i8 input, size_t channels, fv_nn_i8 weights, size_t taps,
                          const int32_t *bias, size_t filters, size_t stride, fv_nn_padding padding,
                          fv_nn_q8 quant, fv_nn_output_i8 output);


fv_nn_status fv_nn_pool(fv_nn_i8 input, size_t window, size_t stride, fv_nn_pool_kind kind,
                        fv_nn_output_i8 output);


fv_nn_status fv_nn_stream_init(fv_nn_stream *stream, fv_nn_output_i8 history, size_t channels);


fv_nn_status fv_nn_stream_push(fv_nn_stream *stream, fv_nn_i8 frame, fv_nn_i8 weights,
                               const int32_t *bias, fv_nn_q8 quant, fv_nn_output_i8 output);
# 5 "fault_nn_v1.h" 2
# 14 "fault_nn_v1.h"
typedef struct {
    const int8_t *weights;
    const int32_t *bias;
    size_t lanes, filters;
    uint32_t quant;
    int32_t lower;
} fv_nn_v1_layer;


int32_t fv_nn_v1_products(const int8_t *left, const int8_t *right, size_t lanes);




fv_nn_status fv_nn_v1_filters(const fv_nn_v1_layer *layer, fv_nn_i8 window, fv_nn_output_i8 output);



void fv_nn_v1_run(const fv_nn_v1_layer *layer, const int8_t *window, int8_t *output);
# 2 "model.c" 2
# 1 "fault_v_isa.h" 1
# 28 "fault_v_isa.h"
static inline int32_t fv_isa_dot4(uint32_t left, uint32_t right) { int32_t result; __asm__(".insn r 0x0b, " "0" ", " "0" ", %0, %1, %2" : "=r"(result) : "r"(left), "r"(right)); return result; }
static inline int32_t fv_isa_mul16(uint32_t left, uint32_t right) { int32_t result; __asm__(".insn r 0x0b, " "1" ", " "0" ", %0, %1, %2" : "=r"(result) : "r"(left), "r"(right)); return result; }
static inline int32_t fv_isa_addsat(uint32_t left, uint32_t right) { int32_t result; __asm__(".insn r 0x0b, " "2" ", " "0" ", %0, %1, %2" : "=r"(result) : "r"(left), "r"(right)); return result; }
static inline int32_t fv_isa_qnt8(uint32_t left, uint32_t right) { int32_t result; __asm__(".insn r 0x0b, " "3" ", " "0" ", %0, %1, %2" : "=r"(result) : "r"(left), "r"(right)); return result; }
static inline uint32_t fv_isa_dot4acc(uint32_t accumulator, uint32_t left, uint32_t right) { __asm__(".insn r 0x0b, " "0" ", 1, %0, %1, %2" : "+r"(accumulator) : "r"(left), "r"(right)); return accumulator; }
static inline uint32_t fv_isa_mac16(uint32_t accumulator, uint32_t left, uint32_t right) { __asm__(".insn r 0x0b, " "1" ", 1, %0, %1, %2" : "+r"(accumulator) : "r"(left), "r"(right)); return accumulator; }
static inline uint32_t fv_isa_add8sat(uint32_t left, uint32_t right) { uint32_t result; __asm__(".insn r 0x0b, " "2" ", " "1" ", %0, %1, %2" : "=r"(result) : "r"(left), "r"(right)); return result; }
static inline uint32_t fv_isa_sub8sat(uint32_t left, uint32_t right) { uint32_t result; __asm__(".insn r 0x0b, " "3" ", " "1" ", %0, %1, %2" : "=r"(result) : "r"(left), "r"(right)); return result; }
static inline int32_t fv_isa_rqnt8(uint32_t left, uint32_t right) { int32_t result; __asm__(".insn r 0x0b, " "4" ", " "1" ", %0, %1, %2" : "=r"(result) : "r"(left), "r"(right)); return result; }
static inline int32_t fv_isa_dot2sat(uint32_t left, uint32_t right) { int32_t result; __asm__(".insn r 0x0b, " "5" ", " "1" ", %0, %1, %2" : "=r"(result) : "r"(left), "r"(right)); return result; }
static inline int32_t fv_isa_dot8(uint32_t left, uint32_t right) { int32_t result; __asm__(".insn r 0x0b, " "6" ", " "1" ", %0, %1, %2" : "=r"(result) : "r"(left), "r"(right)); return result; }
static inline int32_t fv_isa_dot4su(uint32_t left, uint32_t right) { int32_t result; __asm__(".insn r 0x0b, " "7" ", " "1" ", %0, %1, %2" : "=r"(result) : "r"(left), "r"(right)); return result; }
# 3 "model.c" 2

# 1 "mmio.h" 1
# 5 "model.c" 2


static _Alignas(4) int8_t conv0_weight[512];
static _Alignas(4) int32_t conv0_bias[16];

static _Alignas(4) int32_t conv1_bias[24];
static _Alignas(4) int8_t conv2_weight[3072];
static _Alignas(4) int32_t conv2_bias[16];
static _Alignas(4) int8_t fc1_weight[8192];
static _Alignas(4) int32_t fc1_bias[16];
static _Alignas(4) int8_t fc2_weight[160];
static _Alignas(4) int32_t fc2_bias[10];

enum {
    WINDOW = 8192, STRIDE = 256, FRAMES = 32, CHANNELS = 16,
    HIDDEN = 16, CLASSES = 10, SCRATCH = 1024,
    GAP = 0
};

enum { TAPS0 = 32, STRIDE0 = 8, LANES0 = 1, TAPS1 = 8, STRIDE1 = 4, LANES1 = 16, TAPS2 = 8, STRIDE2 = 8, LANES2 = 24, HOP = 8, RING1_AT = 64, RING2_AT = 320, FRAMES_AT = 512 };

static const fv_nn_v1_layer layers[3] = {
    { conv0_weight, conv0_bias, 32, 16, ((uint32_t)(uint16_t)(19166) | (uint32_t)(23) << 16 | (uint32_t)(uint8_t)(0) << 21), 0 },
    { ((int8_t *)0x10010000u), conv1_bias, 128, 24, ((uint32_t)(uint16_t)(27291) | (uint32_t)(23) << 16 | (uint32_t)(uint8_t)(0) << 21), 0 },
    { conv2_weight, conv2_bias, 192, 16, ((uint32_t)(uint16_t)(18896) | (uint32_t)(21) << 16 | (uint32_t)(uint8_t)(0) << 21), 0 },
};
static const fv_nn_v1_layer dense = { fc1_weight, fc1_bias, 512, 16, ((uint32_t)(uint16_t)(19604) | (uint32_t)(22) << 16 | (uint32_t)(uint8_t)(0) << 21), 0 };

int fv_native_read_block(uint8_t *, size_t);
int fv_native_load_parameters(void)
{
    if (!fv_native_read_block((uint8_t *)conv0_weight, 512)) return 0;
    if (!fv_native_read_block((uint8_t *)conv0_bias, 64)) return 0;
    if (!fv_native_read_block((uint8_t *)((int8_t *)0x10010000u), 3072)) return 0;
    if (!fv_native_read_block((uint8_t *)conv1_bias, 96)) return 0;
    if (!fv_native_read_block((uint8_t *)conv2_weight, 3072)) return 0;
    if (!fv_native_read_block((uint8_t *)conv2_bias, 64)) return 0;
    if (!fv_native_read_block((uint8_t *)fc1_weight, 8192)) return 0;
    if (!fv_native_read_block((uint8_t *)fc1_bias, 64)) return 0;
    if (!fv_native_read_block((uint8_t *)fc2_weight, 160)) return 0;
    if (!fv_native_read_block((uint8_t *)fc2_bias, 40)) return 0;
    return 1;
}



typedef uint32_t __attribute__((may_alias)) frame_word;

static void repeat(int8_t *lanes, size_t count, size_t distance)
{
    if (!((count | distance | (uintptr_t)lanes) & 3)) {
        frame_word *word = (frame_word *)lanes;
        for (count /= 4, distance /= 4; count; --count, ++word)
            word[distance] = *word;
        return;
    }
    for (; count; --count, ++lanes)
        lanes[distance] = *lanes;
}

static int8_t relu(int32_t sum)
{
    int32_t value = fv_isa_rqnt8((uint32_t)sum, ((uint32_t)(uint16_t)(19604) | (uint32_t)(22) << 16 | (uint32_t)(uint8_t)(0) << 21));
    return (int8_t)(value > 0 ? value : 0);
}



fv_nn_status fv_native_run_stream(size_t count, int8_t *scratch, size_t capacity,
                                  int32_t *logits, size_t class_count, size_t *prediction)




{




    if (!scratch || !logits || !prediction || capacity < SCRATCH || class_count != CLASSES
            || count < WINDOW || count % STRIDE)
        return FV_NN_INVALID;
    for (size_t i = 0; i < SCRATCH; ++i)
        scratch[i] = 0;
    int8_t *const samples = scratch, *const first = scratch + RING1_AT, *const second = scratch + RING2_AT;
    int8_t *const frames = scratch + FRAMES_AT;

    size_t slot0 = 0, slot1 = 0, slot2 = 0, slot3 = 0;
    for (; count; count -= STRIDE) {
        for (size_t i = STRIDE2; i; --i) {
            for (size_t j = STRIDE1; j; --j) {
                for (size_t k = STRIDE0; k; k -= HOP) {

                    if (!fv_native_read_block((uint8_t *)samples + slot0, HOP))
                        return FV_NN_INVALID;




                    if (TAPS0 != STRIDE0)
                        repeat(samples + slot0, HOP, TAPS0);
                    slot0 += HOP;
                    if (slot0 == TAPS0)
                        slot0 = 0;
                }
                fv_nn_v1_run(&layers[0], samples + slot0, first + slot1);
                if (TAPS1 != STRIDE1)
                    repeat(first + slot1, LANES1, TAPS1 * LANES1);
                slot1 += LANES1;
                if (slot1 == TAPS1 * LANES1)
                    slot1 = 0;
            }
            fv_nn_v1_run(&layers[1], first + slot1, second + slot2);
            if (TAPS2 != STRIDE2)
                repeat(second + slot2, LANES2, TAPS2 * LANES2);
            slot2 += LANES2;
            if (slot2 == TAPS2 * LANES2)
                slot2 = 0;
        }
        fv_nn_v1_run(&layers[2], second + slot2, frames + slot3);
        slot3 += CHANNELS;
        if (slot3 == FRAMES * CHANNELS)
            slot3 = 0;
    }

    _Alignas(4) int8_t hidden[HIDDEN];
    if (GAP) {
        int32_t sums[CHANNELS];
        for (size_t lane = 0; lane < CHANNELS; ++lane) {
            int32_t total = 0;
            for (size_t frame = 0; frame < FRAMES; ++frame)
                total += frames[frame * CHANNELS + lane];
            sums[lane] = total;
        }
        const int8_t *weight = fc1_weight;
        for (size_t unit = 0; unit < HIDDEN; ++unit) {
            uint32_t sum = (uint32_t)fc1_bias[unit];
            for (size_t lane = 0; lane < CHANNELS; ++lane)
                sum = fv_isa_mac16(sum, (uint32_t)sums[lane], (uint32_t)(int32_t)*weight++);
            hidden[unit] = relu((int32_t)sum);
        }
    } else if (!slot3) {
        fv_nn_v1_run(&dense, frames, hidden);
    } else {

        const int8_t *weight = fc1_weight;
        for (size_t unit = 0; unit < HIDDEN; ++unit, weight += FRAMES * CHANNELS) {
            size_t newer = FRAMES * CHANNELS - slot3;
            hidden[unit] = relu(fc1_bias[unit] + fv_nn_v1_products(frames + slot3, weight, newer)
                                + fv_nn_v1_products(frames, weight + newer, slot3));
        }
    }
    for (size_t j = 0; j < CLASSES; ++j)
        logits[j] = fc2_bias[j] + fv_nn_v1_products(hidden, fc2_weight + j * HIDDEN, HIDDEN);
    return fv_nn_argmax_i32((fv_nn_i32){logits, CLASSES}, prediction);
}
