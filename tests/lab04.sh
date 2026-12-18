#!/bin/bash
set -euo pipefail
out=$(realpath "$2")
cd "$1"
verilator --version
riscv64-unknown-elf-gcc --version
v=v2/rtl/v1_zmmul_p
mapfile -t rtl < <(printf '%s\n' "$v"/*.sv | grep -v '_pkg.sv')
mapfile -t cv < <(sed 's/\r$//;s|${DESIGN_RTL_DIR}|rtl|g' cv32e40p_manifest.flist | grep -E '^(\+incdir|rtl/)' | grep -Ev 'tb_wrapper|tracer')
build() {
    local core=$1 top=$2
    shift 2
    verilator --binary -j 4 --timing -Wno-fatal --top-module "$top" --Mdir "$core" -o sim "$@"
}
build B3 tb_fw "$v"/{fault_v_pkg,a_stream_pkg}.sv "${rtl[@]}" model.v fv2_perf.sv tb_fw.sv &
p3=$!
build B4 tb_picorv32 picorv32.v tb_picorv32.v &
p4=$!
build B5 tb_cv32e40p -Wno-BLKANDNBLK -GCOREV_PULP=1 "${cv[@]}" tb_cv32e40p.sv &
p5=$!
failed=0
for pid in "$p3" "$p4" "$p5"; do wait "$pid" || failed=1; done
(( failed == 0 ))
run() (
    core=$1 cell=$2
    dir="${core}_${cell}"
    mkdir "$dir"
    cd "$dir"
    flags=(-march=rv32im)
    case $core in
        B3) flags=(-march=rv32i_zmmul);;
        B5) flags+=(-DB5_XPULP);;
    esac
    riscv64-unknown-elf-gcc "${flags[@]}" -mabi=ilp32 -O2 -Wall -Werror -ffreestanding -nostdlib \
        -nostartfiles -fno-builtin -DMODE_STREAM -DG10_LOGITS -DPLAIN_C -I"../$cell" -T ../link.ld \
        ../crt0.S ../fw.c "../$cell/x_stream.c" -lgcc -o fw.elf
    for section in text data; do
        riscv64-unknown-elf-objcopy -O binary -j ".$section" fw.elf "$section.bin"
        od -An -v -tx4 -w4 "$section.bin" > "$section.hex"
    done
    k=$(awk '/^#define NCLS / {print $3}' "../$cell/model_fw.h" | tr -d '\r')
    g=$(riscv64-unknown-elf-nm fw.elf | awk '/ g_out$/ {print $1}')
    args="text.hex data.hex $((8*(k+1))) $(((16#$g-0x10000000)/4))"
    echo "$args $(wc -l < text.hex) 200000000" > fw_args.txt
    echo "$args 200000000" > cv_args.txt
    echo "$args" > pico_args.txt
    sha256sum fw.elf > "$out/$dir.log"
    timeout 600 "../$core/sim" >> "$out/$dir.log"
)
for core in B3 B4 B5; do
    pids=()
    for cell in pu3_* f9_*; do run "$core" "$cell" & pids+=("$!"); done
    for pid in "${pids[@]}"; do wait "$pid" || failed=1; done
done
exit "$failed"
