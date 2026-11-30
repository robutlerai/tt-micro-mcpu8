/* MCPU8 DAC host for the RP2350: flash at 0x10000000, SRAM at 0x20000000, no .data or .bss (the program keeps its
   state on the stack). The IMAGE_DEF block must lie in the first 4 KB of flash, where the boot ROM looks for it. */
MEMORY
{
    FLASH (rx)  : ORIGIN = 0x10000000, LENGTH = 4M
    RAM   (rwx) : ORIGIN = 0x20000000, LENGTH = 512K
}
ENTRY(reset)
SECTIONS
{
    .vectors : { KEEP(*(.vectors)) } > FLASH
    .image_def : { KEEP(*(.image_def)) } > FLASH
    .config : { KEEP(*(.config)) } > FLASH
    .text : { *(.text*) *(.rodata*) } > FLASH
    .data : { *(.data*) } > RAM AT > FLASH
    .bss (NOLOAD) : { *(.bss*) *(COMMON) } > RAM
    __stack_top = 0x20082000;
    /DISCARD/ : { *(.ARM.exidx*) *(.ARM.attributes) *(.comment) }
}
ASSERT(SIZEOF(.vectors) + SIZEOF(.image_def) + SIZEOF(.config) < 4096, "the IMAGE_DEF must lie in the first 4 KB")
ASSERT(SIZEOF(.data) == 0 && SIZEOF(.bss) == 0, "no .data or .bss: the reset handler does not set them up")
