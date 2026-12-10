ENTRY(_start)
MEMORY {
    IMEM (rx) : ORIGIN = 0x00000000, LENGTH = 16384
    DMEM (rw) : ORIGIN = 0x10000000, LENGTH = 16384
}
SECTIONS {
    .text : { KEEP(*(.text.start)) *(.text .text.*) } > IMEM
    /* IMEM has no data-read path: constants live in DMEM with the initialized data. */
    .data : ALIGN(4) { __data_start = .; *(.rodata .rodata.* .srodata .srodata.*) *(.data .data.* .sdata .sdata.*)
                       . = ALIGN(4); __data_end = .; } > DMEM
    .bss (NOLOAD) : ALIGN(4) { __bss_start = .; *(.bss .bss.* .sbss .sbss.* COMMON) . = ALIGN(4); __bss_end = .; } > DMEM
    __stack_top = ORIGIN(DMEM) + LENGTH(DMEM);
    ASSERT(__stack_top - __bss_end >= 768, "less than 768 bytes of stack")
    /DISCARD/ : { *(.comment) *(.riscv.attributes) *(.note*) *(.eh_frame*) }
}
