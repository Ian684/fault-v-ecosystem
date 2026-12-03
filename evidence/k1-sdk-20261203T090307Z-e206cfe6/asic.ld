ENTRY(_start)
MEMORY { IMEM (rx) : ORIGIN = 0, LENGTH = 16K }
SECTIONS {
    .text : { KEEP(*(.text.start)) *(.text .text.*) } > IMEM
    .unexpected_data : { *(.rodata*) *(.data*) *(.sdata*) *(.bss*) *(.sbss*) *(COMMON) } > IMEM
    ASSERT(SIZEOF(.unexpected_data) == 0, "CPU smoke supports only register-resident code")
}
