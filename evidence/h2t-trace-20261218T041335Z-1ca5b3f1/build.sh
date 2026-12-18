set -eu
src=/mnt/e/Codex/fault-v-ecosystem/.tooling/spike-lf
build=/mnt/e/Codex/fault-v-ecosystem/.tooling/spike-build-lf
g++ -std=c++17 -shared -fPIC -I$build -I$src -I$src/riscv -I$src/fesvr -I$src/softfloat -I$src/disasm -I$src/fdt h2t_trace_halt.cc -o halt.so
verilator --version
riscv64-unknown-elf-gcc --version
$build/spike --help 2>&1 | head -1
verilator --binary --timing -j 6 -Wno-fatal --top-module tb_core -f files.txt >build.log 2>&1
obj_dir/Vtb_core >rtl.log

riscv64-unknown-elf-gcc -nostdlib -march=rv32im_zicsr -mabi=ilp32 -Ttext=0x80000000 timer.s -o timer.elf
timeout 45 $build/spike --extlib=./halt.so --extension=tracehalt --isa=rv32im_zicsr --priv=m -m0x7ffff000:0x11000,0x11000000:0x10000 --instructions=20100 -l --log-commits timer.elf 2>timer.spike

riscv64-unknown-elf-gcc -nostdlib -march=rv32im_zicsr -mabi=ilp32 -Ttext=0x80000000 memory.s -o memory.elf
timeout 45 $build/spike --extlib=./halt.so --extension=tracehalt --isa=rv32im_zicsr --priv=m -m0x7ffff000:0x11000,0x11000000:0x10000 --instructions=100 -l --log-commits memory.elf 2>memory.spike

riscv64-unknown-elf-gcc -nostdlib -march=rv32im_zicsr -mabi=ilp32 -Ttext=0x80000000 illegal.s -o illegal.elf
timeout 45 $build/spike --extlib=./halt.so --extension=tracehalt --isa=rv32im_zicsr --priv=m -m0x7ffff000:0x11000,0x11000000:0x10000 --instructions=5100 -l --log-commits illegal.elf 2>illegal.spike

riscv64-unknown-elf-gcc -nostdlib -march=rv32im_zicsr -mabi=ilp32 -Ttext=0x80000000 alu.s -o alu.elf
timeout 45 $build/spike --extlib=./halt.so --extension=tracehalt --isa=rv32im_zicsr --priv=m -m0x7ffff000:0x11000,0x11000000:0x10000 --instructions=100 -l --log-commits alu.elf 2>alu.spike

riscv64-unknown-elf-gcc -nostdlib -march=rv32im_zicsr -mabi=ilp32 -Ttext=0x80000000 lanes.s -o lanes.elf
timeout 45 $build/spike --extlib=./halt.so --extension=tracehalt --isa=rv32im_zicsr --priv=m -m0x7ffff000:0x11000,0x11000000:0x10000 --instructions=100 -l --log-commits lanes.elf 2>lanes.spike

riscv64-unknown-elf-gcc -nostdlib -march=rv32im_zicsr -mabi=ilp32 -Ttext=0x80000000 csr.s -o csr.elf
timeout 45 $build/spike --extlib=./halt.so --extension=tracehalt --isa=rv32im_zicsr --priv=m -m0x7ffff000:0x11000,0x11000000:0x10000 --instructions=100 -l --log-commits csr.elf 2>csr.spike

riscv64-unknown-elf-gcc -nostdlib -march=rv32im_zicsr -mabi=ilp32 -Ttext=0x80000000 reset.s -o reset.elf
timeout 45 $build/spike --extlib=./halt.so --extension=tracehalt --isa=rv32im_zicsr --priv=m -m0x7ffff000:0x11000,0x11000000:0x10000 --instructions=100 -l --log-commits reset.elf 2>reset.spike

riscv64-unknown-elf-gcc -nostdlib -march=rv32im_zicsr -mabi=ilp32 -Ttext=0x80000000 ecall.s -o ecall.elf
timeout 45 $build/spike --extlib=./halt.so --extension=tracehalt --isa=rv32im_zicsr --priv=m -m0x7ffff000:0x11000,0x11000000:0x10000 --instructions=5100 -l --log-commits ecall.elf 2>ecall.spike

riscv64-unknown-elf-gcc -nostdlib -march=rv32im_zicsr -mabi=ilp32 -Ttext=0x80000000 badcsr.s -o badcsr.elf
timeout 45 $build/spike --extlib=./halt.so --extension=tracehalt --isa=rv32im_zicsr --priv=m -m0x7ffff000:0x11000,0x11000000:0x10000 --instructions=5100 -l --log-commits badcsr.elf 2>badcsr.spike

riscv64-unknown-elf-gcc -nostdlib -march=rv32im_zicsr -mabi=ilp32 -Ttext=0x80000000 misload.s -o misload.elf
timeout 45 $build/spike --extlib=./halt.so --extension=tracehalt --isa=rv32im_zicsr --priv=m -m0x7ffff000:0x11000,0x11000000:0x10000 --instructions=5100 -l --log-commits misload.elf 2>misload.spike

riscv64-unknown-elf-gcc -nostdlib -march=rv32im_zicsr -mabi=ilp32 -Ttext=0x80000000 misstore.s -o misstore.elf
timeout 45 $build/spike --extlib=./halt.so --extension=tracehalt --isa=rv32im_zicsr --priv=m -m0x7ffff000:0x11000,0x11000000:0x10000 --instructions=5100 -l --log-commits misstore.elf 2>misstore.spike

riscv64-unknown-elf-gcc -nostdlib -march=rv32im_zicsr -mabi=ilp32 -Ttext=0x80000000 late.s -o late.elf
timeout 45 $build/spike --extlib=./halt.so --extension=tracehalt --isa=rv32im_zicsr --priv=m -m0x7ffff000:0x11000,0x11000000:0x10000 --instructions=30100 -l --log-commits late.elf 2>late.spike
riscv64-unknown-elf-gcc -nostdlib -march=rv32im_zicsr -mabi=ilp32 -Ttext=0x80000000 raw.s -o raw.elf
timeout 45 $build/spike --extlib=./halt.so --extension=tracehalt --isa=rv32im_zicsr --priv=m -m0x7ffff000:0x11000,0x11000000:0x10000 --instructions=20100 -l --log-commits raw.elf 2>raw.spike
