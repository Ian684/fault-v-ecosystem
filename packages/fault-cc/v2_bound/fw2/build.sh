#!/bin/bash
# build.sh <outdir> [extra cflags, e.g. -DFAST_GAP] [fw bytes, default 2048] (expects fv2_model.h from tools/fv2c.py in
# <outdir>, compiled with the same --fw-bytes); RV32I + Zmmul (host core rtl/v1_zmmul_p)
set -e
o=$1; extra=${2:-}; fwb=${3:-2048}; here=$(cd "$(dirname "$0")" && pwd)
src=fv2_main.c; case " $extra " in *" -DB7_SWSTATE "*) src=fv2_b7.c ;; esac   # G10 B7 (ADR-0025)
sed "s/2048/$fwb/g" "$here/link.ld" > "$o/link.ld"
CC=riscv64-unknown-elf-gcc
$CC -march=rv32i_zmmul -mabi=ilp32 -O2 -Wall -Werror -ffreestanding -nostdlib -nostartfiles -fno-builtin $extra \
    -I"$o" -T "$o/link.ld" "$here/crt0.S" "$here/$src" -lgcc -o "$o/fw.elf"
riscv64-unknown-elf-objcopy -O binary -j .text "$o/fw.elf" "$o/fw.imem.bin"
riscv64-unknown-elf-objcopy -O binary -j .data "$o/fw.elf" "$o/fw.data.bin"
riscv64-unknown-elf-size "$o/fw.elf"
riscv64-unknown-elf-nm "$o/fw.elf" | grep -E " __bss_end$| __bss_start$| _start$"
