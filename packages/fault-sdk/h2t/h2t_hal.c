#include "h2t_hal.h"

#define MMIO32(addr) (*(volatile uint32_t *)(uintptr_t)(addr))
#define CLINT_MSIP         0x02000000u
#define CLINT_MTIMECMP_LO  0x02004000u
#define CLINT_MTIMECMP_HI  0x02004004u
#define CLINT_MTIME_LO     0x0200BFF8u
#define CLINT_MTIME_HI     0x0200BFFCu
#define PLIC_PRIORITY      0x0C000000u
#define PLIC_ENABLE        0x0C002000u
#define PLIC_THRESHOLD     0x0C200000u
#define PLIC_CLAIM         0x0C200004u

uint64_t h2t_mtime(void)
{
    uint32_t hi, lo;
    do {
        hi = MMIO32(CLINT_MTIME_HI);
        lo = MMIO32(CLINT_MTIME_LO);
    } while (hi != MMIO32(CLINT_MTIME_HI));
    return ((uint64_t)hi << 32) | lo;
}

void h2t_mtimecmp_set(uint64_t deadline)
{
    MMIO32(CLINT_MTIMECMP_LO) = UINT32_MAX;
    MMIO32(CLINT_MTIMECMP_HI) = (uint32_t)(deadline >> 32);
    MMIO32(CLINT_MTIMECMP_LO) = (uint32_t)deadline;
}

void h2t_msip_set(int pending)
{
    MMIO32(CLINT_MSIP) = pending != 0;
}

void h2t_plic_enable(uint32_t sources)
{
    MMIO32(PLIC_ENABLE) = sources;
}

void h2t_plic_priority(unsigned source, unsigned priority)
{
    if (source >= 1 && source <= 8)
        MMIO32(PLIC_PRIORITY + 4u * source) = priority;
}

void h2t_plic_threshold(unsigned threshold)
{
    MMIO32(PLIC_THRESHOLD) = threshold;
}

unsigned h2t_plic_claim(void)
{
    return MMIO32(PLIC_CLAIM);
}

void h2t_plic_complete(unsigned source)
{
    MMIO32(PLIC_CLAIM) = source;
}

_Noreturn void h2t_enter_user(void (*entry)(void))
{
    /* Mask M interrupts before setting mepc so a trap cannot overwrite it. */
    H2T_CSR_CLEAR(mstatus, H2T_MSTATUS_MIE | (3u << 11) | (1u << 17));
    H2T_CSR_WRITE(mepc, (uintptr_t)entry);
    __asm__ volatile ("mret" ::: "memory");
    __builtin_unreachable();
}

uint32_t h2t_ecall(uint32_t number, uint32_t argument)
{
    register uint32_t a0 __asm__("a0") = argument;
    register uint32_t a7 __asm__("a7") = number;
    __asm__ volatile ("ecall" : "+r"(a0) : "r"(a7) : "memory");
    return a0;
}

static _Noreturn void unhandled_trap(void)
{
    __asm__ volatile ("csrsi 0x7C0, 1\n\tebreak" ::: "memory");
    for (;;) {}
}

__attribute__((weak)) void h2t_on_msi(void) { unhandled_trap(); }
__attribute__((weak)) void h2t_on_mti(void) { unhandled_trap(); }
__attribute__((weak)) void h2t_on_mei(void) { unhandled_trap(); }

__attribute__((weak)) uint32_t h2t_on_exception(uint32_t cause, uint32_t epc, uint32_t tval)
{
    (void)cause;
    (void)epc;
    (void)tval;
    unhandled_trap();
}

__attribute__((weak)) uint32_t h2t_on_syscall(uint32_t number, uint32_t argument)
{
    (void)number;
    (void)argument;
    return UINT32_MAX;
}

/* saved_args points to a0-a7 at the bottom of the assembly trap frame. */
void h2t_trap_dispatch(uint32_t saved_args[8])
{
    uint32_t cause = H2T_CSR_READ(mcause);
    switch (cause) {
    case 0x80000003u: h2t_on_msi(); return;
    case 0x80000007u: h2t_on_mti(); return;
    case 0x8000000Bu: h2t_on_mei(); return;
    }

    uint32_t epc = H2T_CSR_READ(mepc);
    if (cause == 8u) {
        saved_args[0] = h2t_on_syscall(saved_args[7], saved_args[0]);
        H2T_CSR_WRITE(mepc, epc + 4u);
    } else {
        uint32_t resume = h2t_on_exception(cause, epc, H2T_CSR_READ(mtval));
        H2T_CSR_WRITE(mepc, resume);
    }
}
