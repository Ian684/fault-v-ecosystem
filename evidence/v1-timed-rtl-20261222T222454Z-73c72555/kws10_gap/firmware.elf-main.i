# 0 "main.c"
# 0 "<built-in>"
# 0 "<command-line>"
# 1 "main.c"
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
# 2 "main.c" 2
# 1 "mmio.h" 1
# 3 "main.c" 2
# 1 "scenario_input.h" 1
# 4 "main.c" 2

int fv_native_load_parameters(void);
fv_nn_status fv_native_run_stream(size_t, int8_t *, size_t, int32_t *, size_t, size_t *);







static uint32_t crc;



int fv_native_read_block(uint8_t *target, size_t size)
{
    static const uint32_t steps[16] = {
        0x00000000, 0x1db71064, 0x3b6e20c8, 0x26d930ac, 0x76dc4190, 0x6b6b51f4, 0x4db26158, 0x5005713c,
        0xedb88320, 0xf00f9344, 0xd6d6a3e8, 0xcb61b38c, 0x9b64c2b0, 0x86d3d2d4, 0xa00ae278, 0xbdbdf21c};
    const uint32_t *step = steps;
    uint32_t sum = crc, pins = 0x20000200u, one = 1, eight = 8, nine = 9;
    __asm__("" : "+r"(step), "+r"(pins), "+r"(one), "+r"(eight), "+r"(nine));
    for (const uint8_t *end = target + size; target != end; ++target) {
        uint32_t value = 0, input;
        unsigned polls = 2047;






        for ((*(volatile unsigned *)(pins)) = (nine); (input = (*(volatile unsigned *)(pins + (0x20000204u - 0x20000200u)))) <= one;) if (!--polls) return 0; value += input << (0); for ((*(volatile unsigned *)(pins)) = (eight); (input = (*(volatile unsigned *)(pins + (0x20000204u - 0x20000200u)))) > one;) if (!--polls) return 0; value += input << (1); for ((*(volatile unsigned *)(pins)) = (nine); (input = (*(volatile unsigned *)(pins + (0x20000204u - 0x20000200u)))) <= one;) if (!--polls) return 0; value += input << (2); for ((*(volatile unsigned *)(pins)) = (eight); (input = (*(volatile unsigned *)(pins + (0x20000204u - 0x20000200u)))) > one;) if (!--polls) return 0; value += input << (3);
        for ((*(volatile unsigned *)(pins)) = (nine); (input = (*(volatile unsigned *)(pins + (0x20000204u - 0x20000200u)))) <= one;) if (!--polls) return 0; value += input << (4); for ((*(volatile unsigned *)(pins)) = (eight); (input = (*(volatile unsigned *)(pins + (0x20000204u - 0x20000200u)))) > one;) if (!--polls) return 0; value += input << (5); for ((*(volatile unsigned *)(pins)) = (nine); (input = (*(volatile unsigned *)(pins + (0x20000204u - 0x20000200u)))) <= one;) if (!--polls) return 0; value += input << (6); for ((*(volatile unsigned *)(pins)) = (eight); (input = (*(volatile unsigned *)(pins + (0x20000204u - 0x20000200u)))) > one;) if (!--polls) return 0; value += input << (7);

        value -= 2u << 0 | 2u << 2 | 2u << 4 | 2u << 6;
        sum ^= value;
        sum = sum >> 4 ^ step[sum & 15];
        sum = sum >> 4 ^ step[sum & 15];
        *target = (uint8_t)value;
    }
    crc = sum;
    return 1;
}
# 94 "main.c"
int main(void)
{
    int32_t logits[10u];
    size_t prediction;
    crc = ~0u;
    if (!fv_native_load_parameters() || ~crc != 0xb4cff8d3u)
        return 2;
    crc = ~0u;
    (*(volatile unsigned *)(0x20000200u)) = 1;
    fv_nn_status status = fv_native_run_stream(8192u, (int8_t *)(0x10010000u + 3072u),
                                             1024u, logits, 10u, &prediction);
    (*(volatile unsigned *)(0x20000200u)) = 2;







    if (status != FV_NN_OK || ~crc != 0x47518d3bu)
        return 3;

    for (size_t i = 0; i < 10u; ++i) {
        uint32_t word = (uint32_t)logits[i];



        for (unsigned lane = 0; lane < 4; ++lane)
            (*(volatile unsigned *)(0x20000100u)) = word >> (8 * lane) & 255u;

    }




    (*(volatile unsigned *)(0x20000100u)) = (uint32_t)prediction;
    (*(volatile unsigned *)(0x20000200u)) = 7;
    (*(volatile unsigned *)(0x20000100u)) = 'N';

    return 1;
}
