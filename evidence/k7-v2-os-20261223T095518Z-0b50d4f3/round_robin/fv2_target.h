/* Generated from the locked 2.0 target manifest. */
#ifndef FV2_TARGET_H
#define FV2_TARGET_H
#define FV2_REG32(address) (*(volatile unsigned *)(address))
#define FV2_IMEM 0x00000000u
#define FV2_IMEM_SIZE 16384u
#define FV2_DMEM 0x10000000u
#define FV2_DMEM_SIZE 16384u
#define FV2_SCRATCHPAD 0x10010000u
#define FV2_SCRATCHPAD_SIZE 4096u
#define FV2_CLINT 0x02000000u
#define FV2_CLINT_SIZE 65536u
#define FV2_PLIC 0x0c000000u
#define FV2_PLIC_SIZE 4194304u
#define FV2_PROGRAM_STATUS 0x20000000u
#define FV2_PROGRAM_STATUS_SIZE 4u
#define FV2_UART 0x20000100u
#define FV2_UART_SIZE 12u
#define FV2_GPIO 0x20000200u
#define FV2_GPIO_SIZE 12u
#define FV2_SEQUENCER_MMIO 0x20001000u
#define FV2_SEQUENCER_MMIO_SIZE 4096u
#define FV2_STREAM_IO 0x20002000u
#define FV2_STREAM_IO_SIZE 16u
#define FV2_STREAM_IN (FV2_STREAM_IO + 0x0u)
#define FV2_STREAM_LEVEL (FV2_STREAM_IO + 0x4u)
#define FV2_STREAM_OUT (FV2_STREAM_IO + 0x8u)
static inline unsigned fv2_stream_read(void) { return FV2_REG32(FV2_STREAM_IN); }
static inline void fv2_stream_write(unsigned word) { FV2_REG32(FV2_STREAM_OUT) = word; }
#endif
