exec 2>&1
set -eu
r=riscv64-unknown-elf
$r-gcc --version
verilator --version
verilator --binary --timing --top-module tb_core -Wno-fatal --Mdir obj_dir -j 6 -o ../sim "$@"
for name in normal corrupt; do
    opt=
    if [ "$name" = corrupt ]; then opt=-DCORRUPT; fi
    $r-gcc -march=rv32im_zicsr -mabi=ilp32 -nostdlib -nostartfiles -static \
        -Wl,--no-relax,-Ttext=0,-Tdata=0x10000000 $opt -o "$name.elf" preempt.S
    $r-objdump -d "$name.elf" > "$name.disasm"
    $r-objcopy -O binary -j .text "$name.elf" code.bin
    $r-objcopy -O binary -j .data "$name.elf" data.bin
    echo "$name $(($(stat -c%s code.bin)/4)) $(($(stat -c%s data.bin)/4)) 40000" >> images.txt
    od -An -v -tx4 -w4 code.bin data.bin >> images.txt
done
./sim > sim.log
