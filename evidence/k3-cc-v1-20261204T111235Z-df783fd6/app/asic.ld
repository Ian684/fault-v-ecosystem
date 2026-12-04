ENTRY(_start)
MEMORY {
    IMEM (rx) : ORIGIN = 0, LENGTH = 16K
    DMEM (rw) : ORIGIN = 0x10000000, LENGTH = 16K
}
SECTIONS {
    .text : {
        KEEP(*(.text.start))
        *(.text.init .text .text.*)
        . = ALIGN(4);
    } > IMEM
    .data : {
        __data_start = .;
        *(.data .data.* .sdata .sdata.* .rodata .rodata.* .srodata .srodata.*)
        /* Keep the initialized segment adjacent to any aligned BSS arena. */
        . = ALIGN(16);
        __data_end = .;
    } > DMEM
    .bss (NOLOAD) : {
        __bss_start = .;
        *(.bss .bss.* .sbss .sbss.* COMMON)
        . = ALIGN(4);
        __bss_end = .;
    } > DMEM
    /* This freestanding target has no exception unwinder. */
    /DISCARD/ : { *(.eh_frame .eh_frame.*) }
    __stack_top = ORIGIN(DMEM) + LENGTH(DMEM);
    ASSERT(__bss_end <= __stack_top - 1024, "DMEM exceeds static budget")
}
