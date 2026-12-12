ENTRY(_start)
PHDRS { code PT_LOAD FLAGS(7); }
SECTIONS { .text 0x80000000 : { *(.text) } :code }
