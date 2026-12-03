#define REG32(address) (*(volatile unsigned *)(address))
#define DMA_BASE 0x20000300u
#define UART_DATA 0x20000100u
#define GPIO_OUT 0x20000200u
#define SCRATCH_BASE 0x10010000u
#define JOB_OVERLAP_STATUS 0x400u
#define JOB_CONTROL 0x0u
#define JOB_STATUS 0x4u
#define JOB_SRC_A 0x8u
#define JOB_SRC_B 0xcu
#define JOB_DST 0x10u
#define JOB_COUNT 0x14u
#define JOB_PROGRESS 0x18u
#define JOB_FAULT_ADDR 0x1cu
#define JOB_START 0x1u
#define JOB_CLEAR 0x2u
#define JOB_DONE 0x2u
#define JOB_ERROR 0x4u
