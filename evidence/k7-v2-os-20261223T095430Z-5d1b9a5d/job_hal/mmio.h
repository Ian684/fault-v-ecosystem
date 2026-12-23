#ifndef FV2_OS_MMIO_H
#define FV2_OS_MMIO_H
#include <stdint.h>
#define REG32(a) (*(volatile uint32_t *)(uintptr_t)(a))
#define GPIO_OUT 0x20002008u
#define UART_DATA 0x20002008u
#endif
