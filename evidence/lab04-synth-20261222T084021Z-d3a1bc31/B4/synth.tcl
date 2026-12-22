set_param general.maxThreads 2
read_verilog -sv [list {E:/Codex/fault-v-ecosystem/.tooling/lab04-synth-20261222T084021Z-d3a1bc31/picorv32.v}]
read_xdc core.xdc
synth_design -top picorv32 -part xc7z020clg400-1 -mode out_of_context -generic {ENABLE_FAST_MUL=1 ENABLE_DIV=1 BARREL_SHIFTER=1 ENABLE_REGS_DUALPORT=1 COMPRESSED_ISA=0 PROGADDR_RESET=32'h0 ENABLE_COUNTERS=1}
report_utilization -file utilization.txt
report_timing_summary -file timing.txt
puts FV_SYNTH_COMPLETE
