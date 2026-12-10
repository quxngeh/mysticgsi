SECTIONS { . = 0x159a0; .text : { *(.text.fod_bridge_ioctl) *(.text*) *(.rodata*) } /DISCARD/ : { *(.comment) *(.note*) *(.eh_frame*) } }
