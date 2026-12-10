/* Fault-V 2.0 firmware memory map (ABI v1): IMEM 0x0 (16 KiB code); the firmware owns the top FW bytes of DMEM
   (.data/.rodata/.bss/stack); the rest of DMEM and the scratchpad belong to the model (tools/fv2c.py). */
FW_BYTES = 2048;
MEMORY { IMEM (rx) : ORIGIN = 0x00000000, LENGTH = 16K
         FWRAM (rw) : ORIGIN = 0x10004000 - 2048, LENGTH = 2048 }
SECTIONS {
  .text : { *(.text.start) *(.text*) } > IMEM
  .data : { *(.rodata*) *(.srodata*) *(.data*) *(.sdata*) . = ALIGN(4); } > FWRAM
  .bss (NOLOAD) : { __bss_start = .; *(.bss*) *(.sbss*) *(COMMON) . = ALIGN(4); __bss_end = .; } > FWRAM
  __stack_top = ORIGIN(FWRAM) + LENGTH(FWRAM);
  ASSERT(__bss_end + 768 <= __stack_top, "firmware region overflow: need >= 768 B of stack")
}
