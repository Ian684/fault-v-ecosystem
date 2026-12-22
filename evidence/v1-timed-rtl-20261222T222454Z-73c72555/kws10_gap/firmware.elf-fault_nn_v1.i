# 0 "fault_nn_v1.c"
# 0 "<built-in>"
# 0 "<command-line>"
# 1 "fault_nn_v1.c"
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
# 2 "fault_nn_v1.c" 2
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
# 3 "fault_nn_v1.c" 2
# 1 "mmio.h" 1
# 4 "fault_nn_v1.c" 2

typedef uint32_t __attribute__((may_alias)) lane_word;





static uint32_t pack(const int8_t *lanes, size_t count)
{
    uint32_t word = 0;
    while (count--)
        word = word << 8 | (uint8_t)lanes[count];
    return word;
}

int32_t fv_nn_v1_products(const int8_t *left, const int8_t *right, size_t lanes)
{

    uint32_t sum = 0;
    size_t count = -(uintptr_t)right & 3;
    if (count > lanes)
        count = lanes;
    if (count) {
        sum = (uint32_t)fv_isa_dot4(pack(left, count), pack(right, count));
        left += count;
        right += count;
        lanes -= count;
    }
    const lane_word *y = (const lane_word *)right;
    unsigned skew = (uintptr_t)left & 3;
    size_t words = lanes / 4;
    if (!skew) {
        const lane_word *x = (const lane_word *)left;
        for (count = words / 4; count; --count, x += 4, y += 4) {
            sum = fv_isa_dot4acc(sum, x[0], y[0]);
            sum = fv_isa_dot4acc(sum, x[1], y[1]);
            sum = fv_isa_dot4acc(sum, x[2], y[2]);
            sum = fv_isa_dot4acc(sum, x[3], y[3]);
        }
        for (count = words & 3; count; --count)
            sum = fv_isa_dot4acc(sum, *x++, *y++);
    } else if (words) {

        size_t lead = 4 - skew;
        const lane_word *x = (const lane_word *)(left + lead);
        uint32_t held = pack(left, lead);
        words = (lanes - lead) / 4;
        for (count = words; count; --count) {
            uint32_t next = *x++;
            sum = fv_isa_dot4acc(sum, held | next << 8 * lead, *y++);
            held = next >> 8 * skew;
        }
    }
    for (size_t i = 4 * words; i < lanes; i += count) {
        count = lanes - i < 4 ? lanes - i : 4;
        sum = fv_isa_dot4acc(sum, pack(left + i, count), pack(right + i, count));
    }
    return (int32_t)sum;
}

static inline int8_t finish(int32_t sum, int32_t bias, uint32_t quant, int32_t lower)
{
    int32_t value = fv_isa_rqnt8((uint32_t)fv_isa_addsat((uint32_t)sum, (uint32_t)bias), quant);
    if (value < lower) {
        value = lower;
        __asm__("" : "+r"(value));
    }
    return (int8_t)value;
}


static __attribute__((noinline)) void on_cpu(const fv_nn_v1_layer *layer, const int8_t *window, const int32_t *bias,
                                             int8_t *output)
{
    size_t lanes = layer->lanes;
    const int8_t *row = layer->weights + fv_isa_mul16((uint32_t)(bias - layer->bias), (uint32_t)lanes);
    for (const int32_t *end = layer->bias + layer->filters; bias != end; ++bias, row += lanes)
        *output++ = finish(fv_nn_v1_products(window, row, lanes), *bias, layer->quant, layer->lower);
}

static volatile int32_t total;

static inline void start(uint32_t engine, const int8_t *row)
{
    (*(volatile unsigned *)(engine + 0xcu)) = (uint32_t)(uintptr_t)row;
    (*(volatile unsigned *)(engine + 0x0u)) = 0x1u;
}


static inline int completed(uint32_t engine)
{
    uint32_t status;
    while ((status = (*(volatile unsigned *)(engine + 0x4u))) != 0x2u)
        if (status != 0x1u)
            return 0;
    return 1;
}

void fv_nn_v1_run(const fv_nn_v1_layer *layer, const int8_t *window, int8_t *output)
{
    const int8_t *row = layer->weights;
    const int32_t *bias = layer->bias;
    size_t lanes = layer->lanes;
    uint32_t engine = 0x20000400u;
    __asm__("" : "+r"(engine));
    if (!(((uintptr_t)window | (uintptr_t)row | lanes) & 3) && lanes <= 4096 && !((*(volatile unsigned *)(engine + 0x4u)) & 0x1u)) {
        const int32_t *const last = bias + layer->filters - 1;
        uint32_t quant = layer->quant;
        int32_t lower = layer->lower;
        (*(volatile unsigned *)(engine + 0x8u)) = (uint32_t)(uintptr_t)window;
        (*(volatile unsigned *)(engine + 0x10u)) = (uint32_t)(uintptr_t)&total;
        (*(volatile unsigned *)(engine + 0x14u)) = lanes / 4;
        start(engine, row);
        for (; bias != last; ++bias) {
            __asm__("" : "+r"(engine));
            row += lanes;
            if (!completed(engine))
                goto refused;
            int32_t sum = total;
            start(engine, row);
            *output++ = finish(sum, *bias, quant, lower);
        }
        if (completed(engine)) {
            *output = finish(total, *bias, quant, lower);
            return;
        }
    }
refused:
    on_cpu(layer, window, bias, output);
}


static int overlaps(const void *left, size_t left_size, const void *right, size_t right_size)
{
    uintptr_t a = (uintptr_t)left;
    uintptr_t b = (uintptr_t)right;
    return a <= b ? b - a < left_size : a - b < right_size;
}

fv_nn_status fv_nn_v1_filters(const fv_nn_v1_layer *layer, fv_nn_i8 window, fv_nn_output_i8 output)
{
    if (!layer || (uintptr_t)layer % _Alignof(fv_nn_v1_layer) || !window.data || !output.data || !layer->weights
            || !layer->bias || (uintptr_t)layer->bias % _Alignof(int32_t)
            || layer->lanes - 1 >= 0x7fff 
# 147 "fault_nn_v1.c"
                                            || layer->filters - 1 >= 0x7fff 
# 147 "fault_nn_v1.c"
                                                                               || layer->quant >> 29
            || window.length != layer->lanes || output.length != layer->filters)
        return FV_NN_INVALID;
    size_t weights = (size_t)fv_isa_mul16((uint32_t)layer->lanes, (uint32_t)layer->filters);
    if (overlaps(window.data, window.length, output.data, output.length)
            || overlaps(layer->weights, weights, output.data, output.length)
            || overlaps(layer->bias, layer->filters * sizeof(*layer->bias), output.data, output.length)
            || overlaps(layer, sizeof(*layer), output.data, output.length))
        return FV_NN_ALIAS;
    fv_nn_v1_run(layer, window.data, output.data);
    return FV_NN_OK;
}
