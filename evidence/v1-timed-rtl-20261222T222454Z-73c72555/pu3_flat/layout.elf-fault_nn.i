# 0 "fault_nn.c"
# 0 "<built-in>"
# 0 "<command-line>"
# 1 "fault_nn.c"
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
# 2 "fault_nn.c" 2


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
# 5 "fault_nn.c" 2

static uint32_t pack4(const int8_t *lanes)
{
    return (uint32_t)(uint8_t)lanes[0] | (uint32_t)(uint8_t)lanes[1] << 8
         | (uint32_t)(uint8_t)lanes[2] << 16 | (uint32_t)(uint8_t)lanes[3] << 24;
}


static int valid_view(fv_nn_i8 view)
{
    return view.data && view.length && view.length <= 0xffffffffUL
# 15 "fault_nn.c"
                                                               ;
}


static int overlaps(const void *left, size_t left_size, const void *right, size_t right_size)
{
    uintptr_t a = (uintptr_t)left;
    uintptr_t b = (uintptr_t)right;
    return a <= b ? b - a < left_size : a - b < right_size;
}

static int32_t saturate32(int64_t sum)
{
    if (sum > 0x7fffffffL
# 28 "fault_nn.c"
                      )
        return 0x7fffffffL
# 29 "fault_nn.c"
                       ;
    if (sum < 
# 30 "fault_nn.c" 3 4
             (-0x7fffffffL - 1)
# 30 "fault_nn.c"
                      )
        return 
# 31 "fault_nn.c" 3 4
              (-0x7fffffffL - 1)
# 31 "fault_nn.c"
                       ;
    return (int32_t)sum;
}

static int8_t saturate8(int64_t value)
{
    if (value > 0x7f
# 37 "fault_nn.c"
                       )
        return 0x7f
# 38 "fault_nn.c"
                      ;
    if (value < 
# 39 "fault_nn.c" 3 4
               (-0x7f - 1)
# 39 "fault_nn.c"
                       )
        return 
# 40 "fault_nn.c" 3 4
              (-0x7f - 1)
# 40 "fault_nn.c"
                      ;
    return (int8_t)value;
}

static int valid_tensor(const fv_nn_tensor_i8 *view)
{
    if (!view->data || !view->bytes || !view->rows || !view->columns || view->columns > 0xffffffffUL
            
# 47 "fault_nn.c"
           || !view->row_stride || !view->column_stride
            || (unsigned)view->region > FV_NN_REGION_READ_ONLY)
        return 0;
    if (view->rows - 1 > (view->bytes - 1) / view->row_stride)
        return 0;
    size_t remaining = view->bytes - 1 - (view->rows - 1) * view->row_stride;
    if (view->columns - 1 > remaining / view->column_stride)
        return 0;
    size_t last = (view->rows - 1) * view->row_stride + (view->columns - 1) * view->column_stride;
    return last <= 0xffffffffU 
# 56 "fault_nn.c"
                              - (uintptr_t)view->data;
}

fv_nn_status fv_nn_tensor_dot_rows(const fv_nn_tensor_i8 *left, const fv_nn_tensor_i8 *right,
                                  int32_t bias, const fv_nn_workspace_i32 *output, uint32_t owner)
{
    if (!left || !right || !output
            || (uintptr_t)left % _Alignof(fv_nn_tensor_i8)
            || (uintptr_t)right % _Alignof(fv_nn_tensor_i8)
            || (uintptr_t)output % _Alignof(fv_nn_workspace_i32)
            || !valid_tensor(left) || !valid_tensor(right) || left->rows != right->rows
            || left->columns != right->columns || !output->data || !owner || output->owner != owner
            || (unsigned)output->region >= FV_NN_REGION_READ_ONLY
            || (uintptr_t)output->data % _Alignof(int32_t)
            || left->rows > output->bytes / sizeof(*output->data))
        return FV_NN_INVALID;
    size_t used = left->rows * sizeof(*output->data);
    if (used - 1 > 0xffffffffU 
# 73 "fault_nn.c"
                              - (uintptr_t)output->data)
        return FV_NN_INVALID;
    if (overlaps(left->data, left->bytes, output->data, used)
            || overlaps(right->data, right->bytes, output->data, used)
            || overlaps(left, sizeof(*left), output->data, used)
            || overlaps(right, sizeof(*right), output->data, used)
            || overlaps(output, sizeof(*output), output->data, used))
        return FV_NN_ALIAS;
    for (size_t row = 0; row < left->rows; ++row) {
        const int8_t *a = left->data + row * left->row_stride;
        const int8_t *b = right->data + row * right->row_stride;
        int64_t accumulator = bias;
        for (size_t col = 0; col < left->columns; ++col)
            accumulator += ((int32_t)a[col * left->column_stride] - left->zero_point)
                         * ((int32_t)b[col * right->column_stride] - right->zero_point);
        output->data[row] = saturate32(accumulator);
    }
    return FV_NN_OK;
}

static int64_t products(const int8_t *left, const int8_t *right, size_t length)
{
    int64_t sum = 0;
    size_t i = 0;

    for (; length - i >= 4; i += 4)
        sum += fv_isa_dot4(pack4(left + i), pack4(right + i));

    for (; i < length; ++i)
        sum += (int32_t)left[i] * right[i];
    return sum;
}

static int8_t requantize(int32_t input, fv_nn_q8 quant)
{

    uint32_t parameters = (uint32_t)(uint16_t)quant.multiplier | (uint32_t)quant.shift << 16
                        | (uint32_t)(uint8_t)quant.zero_point << 21;
    return (int8_t)fv_isa_rqnt8((uint32_t)input, parameters);
# 120 "fault_nn.c"
}

fv_nn_status fv_nn_dot(fv_nn_i8 left, fv_nn_i8 right, int32_t bias, int32_t *output)
{
    if (!valid_view(left) || !valid_view(right) || left.length != right.length || !output
            || (uintptr_t)output % _Alignof(int32_t))
        return FV_NN_INVALID;
    if (overlaps(left.data, left.length, output, sizeof(*output))
            || overlaps(right.data, right.length, output, sizeof(*output)))
        return FV_NN_ALIAS;
    *output = saturate32(products(left.data, right.data, left.length) + bias);
    return FV_NN_OK;
}

fv_nn_status fv_nn_dense(fv_nn_i8 input, fv_nn_i8 weights, const int32_t *bias,
                         size_t outputs, fv_nn_q8 quant, int8_t *output)
{
    if (!valid_view(input) || !valid_view(weights) || !outputs || !bias || !output
            || (uintptr_t)bias % _Alignof(int32_t) || quant.shift > 31
            || outputs > 0xffffffffU 
# 139 "fault_nn.c"
                                 / sizeof(*bias)
            || weights.length % outputs || weights.length / outputs != input.length)
        return FV_NN_INVALID;
    if (overlaps(input.data, input.length, output, outputs)
            || overlaps(weights.data, weights.length, output, outputs)
            || overlaps(bias, outputs * sizeof(*bias), output, outputs))
        return FV_NN_ALIAS;
    for (size_t row = 0; row < outputs; ++row) {
        int32_t acc = saturate32(products(input.data, weights.data + row * input.length, input.length)
                                 + bias[row]);
        output[row] = requantize(acc, quant);
    }
    return FV_NN_OK;
}

fv_nn_status fv_nn_requantize(int32_t input, fv_nn_q8 quant, int8_t *output)
{
    if (!output || quant.shift > 31)
        return FV_NN_INVALID;
    *output = requantize(input, quant);
    return FV_NN_OK;
}

fv_nn_status fv_nn_argmax(fv_nn_i8 input, size_t *index)
{
    if (!valid_view(input) || !index || (uintptr_t)index % _Alignof(size_t))
        return FV_NN_INVALID;
    if (overlaps(input.data, input.length, index, sizeof(*index)))
        return FV_NN_ALIAS;
    size_t best = 0;
    for (size_t i = 1; i < input.length; ++i)
        if (input.data[i] > input.data[best])
            best = i;
    *index = best;
    return FV_NN_OK;
}

fv_nn_status fv_nn_binary(fv_nn_i8 left, fv_nn_i8 right, fv_nn_binary_op op, fv_nn_output_i8 output)
{
    if (!valid_view(left) || !valid_view(right) || left.length != right.length
            || !output.data || output.length != left.length || (op != FV_NN_ADD && op != FV_NN_SUB))
        return FV_NN_INVALID;
    if (overlaps(left.data, left.length, output.data, output.length)
            || overlaps(right.data, right.length, output.data, output.length))
        return FV_NN_ALIAS;
    for (size_t i = 0; i < left.length; ++i) {
        int value = op == FV_NN_ADD ? left.data[i] + right.data[i] : left.data[i] - right.data[i];
        output.data[i] = saturate8(value);
    }
    return FV_NN_OK;
}

fv_nn_status fv_nn_clamp(fv_nn_i8 input, int8_t lower, int8_t upper, fv_nn_output_i8 output)
{
    if (!valid_view(input) || lower > upper || !output.data || output.length != input.length)
        return FV_NN_INVALID;
    if (overlaps(input.data, input.length, output.data, output.length))
        return FV_NN_ALIAS;
    for (size_t i = 0; i < input.length; ++i) {
        int8_t value = input.data[i];
        output.data[i] = value < lower ? lower : (value > upper ? upper : value);
    }
    return FV_NN_OK;
}

fv_nn_status fv_nn_conv1d(fv_nn_i8 input, size_t channels, fv_nn_i8 weights, size_t taps,
                          const int32_t *bias, size_t filters, size_t stride, fv_nn_padding padding,
                          fv_nn_q8 quant, fv_nn_output_i8 output)
{
    if (!valid_view(input) || !valid_view(weights) || !output.data || !bias
            || (uintptr_t)bias % _Alignof(int32_t) || !channels || !taps || !filters || !stride
            || quant.shift > 31 || (padding != FV_NN_VALID && padding != FV_NN_CAUSAL)
            || input.length % channels || weights.length % filters
            || filters > 0xffffffffU 
# 212 "fault_nn.c"
                                 / sizeof(*bias))
        return FV_NN_INVALID;
    size_t filter_size = weights.length / filters;
    if (filter_size % channels || filter_size / channels != taps)
        return FV_NN_INVALID;
    size_t frames = input.length / channels;
    size_t left_pad = padding == FV_NN_CAUSAL ? taps - 1 : 0;
    if (frames > 0xffffffffU 
# 219 "fault_nn.c"
                         - left_pad || frames + left_pad < taps)
        return FV_NN_INVALID;
    size_t output_frames = 1 + (frames + left_pad - taps) / stride;
    if (output.length % filters || output.length / filters != output_frames)
        return FV_NN_INVALID;
    if (overlaps(input.data, input.length, output.data, output.length)
            || overlaps(weights.data, weights.length, output.data, output.length)
            || overlaps(bias, filters * sizeof(*bias), output.data, output.length))
        return FV_NN_ALIAS;
    for (size_t frame = 0; frame < output_frames; ++frame) {
        size_t first = frame * stride;
        size_t first_tap = first < left_pad ? left_pad - first : 0;
        for (size_t filter = 0; filter < filters; ++filter) {
            int64_t acc = bias[filter];
            for (size_t tap = first_tap; tap < taps; ++tap) {
                size_t sample = (first + tap - left_pad) * channels;
                size_t weight = filter * filter_size + tap * channels;
                acc += products(input.data + sample, weights.data + weight, channels);
            }
            output.data[frame * filters + filter] = requantize(saturate32(acc), quant);
        }
    }
    return FV_NN_OK;
}

fv_nn_status fv_nn_pool(fv_nn_i8 input, size_t window, size_t stride, fv_nn_pool_kind kind,
                        fv_nn_output_i8 output)
{
    if (!valid_view(input) || !window || !stride || window > input.length || !output.data
            || output.length != 1 + (input.length - window) / stride
            || (kind != FV_NN_MAX_POOL && kind != FV_NN_AVG_POOL))
        return FV_NN_INVALID;
    if (overlaps(input.data, input.length, output.data, output.length))
        return FV_NN_ALIAS;
    for (size_t i = 0; i < output.length; ++i) {
        const int8_t *start = input.data + i * stride;
        if (kind == FV_NN_MAX_POOL) {
            int8_t maximum = start[0];
            for (size_t j = 1; j < window; ++j)
                if (start[j] > maximum)
                    maximum = start[j];
            output.data[i] = maximum;
        } else {
            int64_t sum = 0;
            for (size_t j = 0; j < window; ++j)
                sum += start[j];
            int64_t magnitude = sum < 0 ? -sum : sum;
            int64_t mean = (magnitude + (int64_t)(window / 2)) / (int64_t)window;
            output.data[i] = (int8_t)(sum < 0 ? -mean : mean);
        }
    }
    return FV_NN_OK;
}

fv_nn_status fv_nn_stream_init(fv_nn_stream *stream, fv_nn_output_i8 history, size_t channels)
{
    if (!stream || (uintptr_t)stream % _Alignof(fv_nn_stream) || !history.data || !history.length
            || history.length > 0xffffffffUL 
# 276 "fault_nn.c"
                                          || !channels || history.length % channels)
        return FV_NN_INVALID;
    if (overlaps(stream, sizeof(*stream), history.data, history.length))
        return FV_NN_ALIAS;
    for (size_t i = 0; i < history.length; ++i)
        history.data[i] = 0;
    *stream = (fv_nn_stream){history, channels, 0};
    return FV_NN_OK;
}

fv_nn_status fv_nn_stream_push(fv_nn_stream *stream, fv_nn_i8 frame, fv_nn_i8 weights,
                               const int32_t *bias, fv_nn_q8 quant, fv_nn_output_i8 output)
{
    if (!stream || (uintptr_t)stream % _Alignof(fv_nn_stream) || !valid_view(frame)
            || !valid_view(weights) || !bias || (uintptr_t)bias % _Alignof(int32_t)
            || !output.data || !output.length || quant.shift > 31
            || output.length > 0xffffffffU 
# 292 "fault_nn.c"
                                       / sizeof(*bias))
        return FV_NN_INVALID;
    fv_nn_output_i8 history = stream->history;
    size_t channels = stream->channels;
    if (!history.data || !history.length || history.length > 0xffffffffUL 
# 296 "fault_nn.c"
                                                                       || !channels
            || frame.length != channels || history.length % channels
            || weights.length % output.length || weights.length / output.length != history.length)
        return FV_NN_INVALID;
    size_t taps = history.length / channels;
    size_t cursor = stream->cursor;
    if (cursor >= taps)
        return FV_NN_INVALID;
    size_t bias_size = output.length * sizeof(*bias);
    if (overlaps(history.data, history.length, frame.data, frame.length)
            || overlaps(history.data, history.length, weights.data, weights.length)
            || overlaps(history.data, history.length, bias, bias_size)
            || overlaps(history.data, history.length, stream, sizeof(*stream))
            || overlaps(stream, sizeof(*stream), frame.data, frame.length)
            || overlaps(stream, sizeof(*stream), weights.data, weights.length)
            || overlaps(stream, sizeof(*stream), bias, bias_size)
            || overlaps(output.data, output.length, stream, sizeof(*stream))
            || overlaps(output.data, output.length, history.data, history.length)
            || overlaps(output.data, output.length, frame.data, frame.length)
            || overlaps(output.data, output.length, weights.data, weights.length)
            || overlaps(output.data, output.length, bias, bias_size))
        return FV_NN_ALIAS;
    for (size_t channel = 0; channel < channels; ++channel)
        history.data[cursor * channels + channel] = frame.data[channel];
    size_t oldest = cursor + 1 == taps ? 0 : cursor + 1;
    for (size_t filter = 0; filter < output.length; ++filter) {
        int64_t acc = bias[filter];
        size_t row = oldest;
        for (size_t tap = 0; tap < taps; ++tap) {
            size_t weight = filter * history.length + tap * channels;
            acc += products(history.data + row * channels, weights.data + weight, channels);
            row = row + 1 == taps ? 0 : row + 1;
        }
        output.data[filter] = requantize(saturate32(acc), quant);
    }
    stream->cursor = oldest;
    return FV_NN_OK;
}

fv_nn_status fv_nn_matmul(fv_nn_i8 input, size_t features, fv_nn_i8 weights,
                          const int32_t *bias, fv_nn_q8 quant, fv_nn_output_i8 output)
{
    if (!valid_view(input) || !valid_view(weights) || !features || !bias || !output.data
            || (uintptr_t)bias % _Alignof(int32_t) || quant.shift > 31
            || input.length % features || weights.length % features)
        return FV_NN_INVALID;
    size_t filters = weights.length / features;
    size_t rows = input.length / features;
    if (filters > 0xffffffffU 
# 344 "fault_nn.c"
                          / sizeof(*bias) || output.length % rows || output.length / rows != filters)
        return FV_NN_INVALID;
    if (overlaps(input.data, input.length, output.data, output.length)
            || overlaps(weights.data, weights.length, output.data, output.length)
            || overlaps(bias, filters * sizeof(*bias), output.data, output.length))
        return FV_NN_ALIAS;
    for (size_t row = 0; row < rows; ++row) {
        fv_nn_i8 source = {input.data + row * features, features};
        fv_nn_dense(source, weights, bias, filters, quant, output.data + row * filters);
    }
    return FV_NN_OK;
}

static int valid_i32(fv_nn_i32 input)
{
    return input.data && input.length && input.length <= 0xffffffffU 
# 359 "fault_nn.c"
                                                                 / sizeof(*input.data)
        && (uintptr_t)input.data % _Alignof(int32_t) == 0;
}

fv_nn_status fv_nn_binary_i32(fv_nn_i32 left, fv_nn_i32 right, fv_nn_binary_op op,
                             fv_nn_output_i32 output)
{
    if (!valid_i32(left) || !valid_i32(right) || left.length != right.length
            || !valid_i32((fv_nn_i32){output.data, output.length}) || left.length != output.length
            || (op != FV_NN_ADD && op != FV_NN_SUB))
        return FV_NN_INVALID;
    size_t bytes = output.length * sizeof(*output.data);
    if (overlaps(left.data, bytes, output.data, bytes) || overlaps(right.data, bytes, output.data, bytes))
        return FV_NN_ALIAS;
    for (size_t i = 0; i < output.length; ++i) {
        int64_t a = left.data[i], b = right.data[i];
        output.data[i] = saturate32(op == FV_NN_ADD ? a + b : a - b);
    }
    return FV_NN_OK;
}

fv_nn_status fv_nn_clamp_i32(fv_nn_i32 input, int32_t lower, int32_t upper, fv_nn_output_i32 output)
{
    if (!valid_i32(input) || !valid_i32((fv_nn_i32){output.data, output.length})
            || input.length != output.length || lower > upper)
        return FV_NN_INVALID;
    size_t bytes = input.length * sizeof(*input.data);
    if (overlaps(input.data, bytes, output.data, bytes))
        return FV_NN_ALIAS;
    for (size_t i = 0; i < input.length; ++i) {
        int32_t value = input.data[i];
        output.data[i] = value < lower ? lower : (value > upper ? upper : value);
    }
    return FV_NN_OK;
}

fv_nn_status fv_nn_argmax_i32(fv_nn_i32 input, size_t *index)
{
    if (!valid_i32(input) || !index || (uintptr_t)index % _Alignof(size_t))
        return FV_NN_INVALID;
    if (overlaps(input.data, input.length * sizeof(*input.data), index, sizeof(*index)))
        return FV_NN_ALIAS;
    size_t best = 0;
    for (size_t i = 1; i < input.length; ++i)
        if (input.data[i] > input.data[best])
            best = i;
    *index = best;
    return FV_NN_OK;
}
