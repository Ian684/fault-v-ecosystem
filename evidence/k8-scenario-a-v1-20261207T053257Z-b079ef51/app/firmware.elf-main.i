# 0 "main.c"
# 0 "<built-in>"
# 0 "<command-line>"
# 1 "main.c"
# 1 "fault_v_isa.h" 1



# 1 "/usr/lib/gcc/riscv64-unknown-elf/13.2.0/include/stdint.h" 1 3 4
# 34 "/usr/lib/gcc/riscv64-unknown-elf/13.2.0/include/stdint.h" 3 4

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
# 5 "fault_v_isa.h" 2
# 28 "fault_v_isa.h"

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
# 2 "main.c" 2
# 1 "fault_v_job.h" 1




# 1 "mmio.h" 1
# 6 "fault_v_job.h" 2

typedef enum { FV_JOB_DMA, FV_JOB_DOT4 } fv_job_engine;
typedef enum {
    FV_JOB_OK, FV_JOB_INVALID, FV_JOB_BUSY, FV_JOB_ERROR, FV_JOB_TIMEOUT, FV_JOB_IDLE
} fv_job_result;

typedef struct {
    uint32_t status;
    uint32_t progress;
    uint32_t fault_address;
} fv_job_observation;

static inline uint32_t fv_job_base(fv_job_engine engine)
{
    if (engine == FV_JOB_DMA)
        return 0x20000300u;
    if (engine == FV_JOB_DOT4)
        return 0x20000400u;
    return 0;
}



static inline fv_job_result fv_job_submit(fv_job_engine engine, uint32_t src_a, uint32_t src_b,
                                           uint32_t destination, uint32_t count)
{
    uint32_t base = fv_job_base(engine);
    if (!base || !count || count > 1024 || ((src_a | src_b | destination) & 3))
        return FV_JOB_INVALID;
    if ((*(volatile unsigned *)(base + 0x4u)) & 0x1u)
        return FV_JOB_BUSY;
    (*(volatile unsigned *)(base + 0x8u)) = src_a;
    if (engine == FV_JOB_DOT4)
        (*(volatile unsigned *)(base + 0xcu)) = src_b;
    (*(volatile unsigned *)(base + 0x10u)) = destination;
    (*(volatile unsigned *)(base + 0x14u)) = count;
    (*(volatile unsigned *)(base + 0x0u)) = 0x1u;
    return FV_JOB_OK;
}

static inline fv_job_result fv_job_wait(fv_job_engine engine, uint32_t max_polls,
                                         fv_job_observation *observed)
{
    uint32_t base = fv_job_base(engine);
    if (!base || !observed)
        return FV_JOB_INVALID;
    *observed = (fv_job_observation){0};
    for (uint32_t i = 0; i < max_polls; ++i) {
        uint32_t status = (*(volatile unsigned *)(base + 0x4u));
        if (status & 0x2u) {
            observed->status = status;
            observed->progress = (*(volatile unsigned *)(base + 0x18u));
            observed->fault_address = (*(volatile unsigned *)(base + 0x1cu));
            return status & 0x4u ? FV_JOB_ERROR : FV_JOB_OK;
        }
        observed->status = status;
        if (!(status & 0x1u))
            return FV_JOB_IDLE;
    }
    return FV_JOB_TIMEOUT;
}

static inline fv_job_result fv_job_clear(fv_job_engine engine)
{
    uint32_t base = fv_job_base(engine);
    if (!base)
        return FV_JOB_INVALID;
    if ((*(volatile unsigned *)(base + 0x4u)) & 0x1u)
        return FV_JOB_BUSY;
    (*(volatile unsigned *)(base + 0x0u)) = 0x2u;
    return FV_JOB_OK;
}
# 3 "main.c" 2

volatile uint32_t capture[] = {0x04030201u, 0x0403feffu};
static volatile uint32_t completed;

int main(void)
{
    fv_job_observation observed;
    volatile const uint32_t *const copied = (volatile const uint32_t *)0x10010000u;
    if (completed || capture[0] != 0x04030201u || capture[1] != 0x0403feffu)
        return 2;
    if (fv_job_submit(FV_JOB_DMA, (uint32_t)capture, 0, 0x10010000u, 2) != FV_JOB_OK ||
        fv_job_wait(FV_JOB_DMA, 256, &observed) != FV_JOB_OK || observed.progress != 2)
        return 3;
    int32_t score = fv_isa_dot4(copied[0], 0x01010101u) + fv_isa_dot4(copied[1], 0x01010101u);
    if (score != 14)
        return 4;

    volatile int32_t dividend = -12345;
    volatile int32_t divisor = 37;
    volatile uint32_t unsigned_left = 12345, unsigned_right = 37;
    if (dividend / divisor != -333 || dividend % divisor != -24
        || unsigned_left / unsigned_right != 333u || unsigned_left % unsigned_right != 24u
        || unsigned_left * unsigned_right != 456765u)
        return 9;
    completed = 1;
    capture[0] = 0;
    (*(volatile unsigned *)(0x20000200u)) = (uint32_t)score;
    (*(volatile unsigned *)(0x20000100u)) = 'A';
    return 1;
}
