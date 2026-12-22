#!/bin/bash
# Build the three LAB04 simulators in the folder staged by run_lab04_ecg.py. Same flags as lab04.sh, one after another
# to keep the memory use low. VERILATOR_FLAGS adds flags for a faster simulator (the registered run uses it).
set -euo pipefail
cd "$1"
verilator --version
riscv64-unknown-elf-gcc --version | head -1
v=v2/rtl/v1_zmmul_p
mapfile -t rtl < <(printf '%s\n' "$v"/*.sv | grep -v '_pkg.sv')
mapfile -t cv < <(sed 's/\r$//;s|${DESIGN_RTL_DIR}|rtl|g' cv32e40p_manifest.flist | grep -E '^(\+incdir|rtl/)' | grep -Ev 'tb_wrapper|tracer')
build() {
    local core=$1 top=$2
    shift 2
    verilator --binary -j 4 --timing -Wno-fatal --top-module "$top" --Mdir "$core" -o sim ${VERILATOR_FLAGS:-} "$@"
}
build B3 tb_fw "$v"/{fault_v_pkg,a_stream_pkg}.sv "${rtl[@]}" model.v fv2_perf.sv tb_fw.sv
build B4 tb_picorv32 picorv32.v tb_picorv32.v
build B5 tb_cv32e40p -Wno-BLKANDNBLK -GCOREV_PULP=1 "${cv[@]}" tb_cv32e40p.sv
