#ifndef FAULT_V_ISA_H
#define FAULT_V_ISA_H

#include <stdint.h>

/* Host versions of the custom instructions that the fast kernels use, for tests only. check_kernels.c compares each
 * with the words recorded from RTL. */

static inline int32_t fv_isa_dot4(uint32_t left, uint32_t right)
{
    int32_t sum = 0;
    for (unsigned at = 0; at < 32; at += 8)
        sum += (int8_t)(left >> at) * (int8_t)(right >> at);
    return sum;
}

static inline int32_t fv_isa_mul16(uint32_t left, uint32_t right)
{
    return (int16_t)left * (int16_t)right;
}

static inline uint32_t fv_isa_dot4acc(uint32_t sum, uint32_t left, uint32_t right)
{
    return sum + (uint32_t)fv_isa_dot4(left, right);
}

static inline uint32_t fv_isa_mac16(uint32_t sum, uint32_t left, uint32_t right)
{
    return sum + (uint32_t)fv_isa_mul16(left, right);
}

static inline int32_t fv_isa_addsat(uint32_t left, uint32_t right)
{
    int64_t sum = (int64_t)(int32_t)left + (int32_t)right;
    return sum > INT32_MAX ? INT32_MAX : sum < INT32_MIN ? INT32_MIN : (int32_t)sum;
}

static inline int32_t fv_isa_rqnt8(uint32_t value, uint32_t quant)
{
    int64_t product = (int64_t)(int32_t)value * (int16_t)quant;
    int64_t divisor = INT64_C(1) << (quant >> 16 & 31);
    int64_t size = product < 0 ? -product : product;
    int64_t rounded = size / divisor + (2 * (size % divisor) >= divisor);
    rounded = (product < 0 ? -rounded : rounded) + (int8_t)(quant >> 21);
    return rounded > INT8_MAX ? INT8_MAX : rounded < INT8_MIN ? INT8_MIN : (int32_t)rounded;
}

#endif
