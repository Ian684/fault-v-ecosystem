#ifndef FAULT_V_ISA_H
#define FAULT_V_ISA_H

#include <stdint.h>

#if !defined(__GNUC__) || !defined(__riscv_xlen) || __riscv_xlen != 32
#error "Fault-V custom instructions require a GCC-compatible RV32 target"
#endif

/* Fault-V 1.0 custom-0, funct3, funct7. Packed results are register bit patterns. */
#define FV_ISA_BINARY(name, result_type, f3, f7)                          \
    static inline result_type name(uint32_t left, uint32_t right)       \
    {                                                                   \
        result_type result;                                             \
        __asm__(".insn r 0x0b, " #f3 ", " #f7 ", %0, %1, %2"           \
                : "=r"(result) : "r"(left), "r"(right));                  \
        return result;                                                  \
    }

#define FV_ISA_ACCUMULATE(name, f3)                                      \
    static inline uint32_t name(uint32_t accumulator, uint32_t left, uint32_t right) \
    {                                                                   \
        __asm__(".insn r 0x0b, " #f3 ", 1, %0, %1, %2"                   \
                : "+r"(accumulator) : "r"(left), "r"(right));             \
        return accumulator;                                             \
    }

FV_ISA_BINARY(fv_isa_dot4, int32_t, 0, 0)
FV_ISA_BINARY(fv_isa_mul16, int32_t, 1, 0)
FV_ISA_BINARY(fv_isa_addsat, int32_t, 2, 0)
FV_ISA_BINARY(fv_isa_qnt8, int32_t, 3, 0)
FV_ISA_ACCUMULATE(fv_isa_dot4acc, 0)
FV_ISA_ACCUMULATE(fv_isa_mac16, 1)
FV_ISA_BINARY(fv_isa_add8sat, uint32_t, 2, 1)
FV_ISA_BINARY(fv_isa_sub8sat, uint32_t, 3, 1)
FV_ISA_BINARY(fv_isa_rqnt8, int32_t, 4, 1)
FV_ISA_BINARY(fv_isa_dot2sat, int32_t, 5, 1)
FV_ISA_BINARY(fv_isa_dot8, int32_t, 6, 1)
FV_ISA_BINARY(fv_isa_dot4su, int32_t, 7, 1)

#undef FV_ISA_BINARY
#undef FV_ISA_ACCUMULATE

#endif
