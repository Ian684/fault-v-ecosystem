#ifndef FAULT_SDK_H2T_HAL_H
#define FAULT_SDK_H2T_HAL_H

#include <stdint.h>

/* CSR names or immediate addresses. CSR operations are compiler barriers. */
#define H2T_CSR_READ(csr) ({ \
    uint32_t value; \
    __asm__ volatile ("csrr %0, " #csr : "=r"(value) :: "memory"); \
    value; \
})
#define H2T_CSR_WRITE(csr, value) \
    __asm__ volatile ("csrw " #csr ", %0" :: "rK"((uint32_t)(value)) : "memory")
#define H2T_CSR_SET(csr, mask) \
    __asm__ volatile ("csrs " #csr ", %0" :: "rK"((uint32_t)(mask)) : "memory")
#define H2T_CSR_CLEAR(csr, mask) \
    __asm__ volatile ("csrc " #csr ", %0" :: "rK"((uint32_t)(mask)) : "memory")

#define H2T_MSTATUS_MIE (1u << 3)
#define H2T_MIE_MSIE    (1u << 3)
#define H2T_MIE_MTIE    (1u << 7)
#define H2T_MIE_MEIE    (1u << 11)

uint64_t h2t_mtime(void);
void h2t_mtimecmp_set(uint64_t deadline);
void h2t_msip_set(int pending);

/* One M-mode context. Set an enable mask with bit i for source i (1-8). */
void h2t_plic_enable(uint32_t sources);
void h2t_plic_priority(unsigned source, unsigned priority);
void h2t_plic_threshold(unsigned threshold);
unsigned h2t_plic_claim(void);
void h2t_plic_complete(unsigned source);

/* Configure PMP first. This trusted U entry shares the current stack and
 * must not return as a C function. Build crt0 with -DH2T_ENABLE_TRAPS. */
_Noreturn void h2t_enter_user(void (*entry)(void));
/* U syscall ABI: a7 = number, a0 = argument/result. */
uint32_t h2t_ecall(uint32_t number, uint32_t argument);

/* Override these hooks in the application. IRQ hooks clear their source.
 * Keep interrupts masked in hooks. Exception hooks return a resume PC. */
void h2t_on_msi(void);
void h2t_on_mti(void);
void h2t_on_mei(void);
uint32_t h2t_on_exception(uint32_t cause, uint32_t epc, uint32_t tval);
uint32_t h2t_on_syscall(uint32_t number, uint32_t argument);

#endif
