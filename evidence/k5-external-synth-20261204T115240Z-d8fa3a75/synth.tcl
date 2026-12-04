set_param general.maxThreads 2
read_verilog -sv {picorv32.v}
read_xdc core.xdc
synth_design -top picorv32 -part xc7z020clg400-1 -mode out_of_context -generic {ENABLE_MUL=1 ENABLE_DIV=1 ENABLE_IRQ=0 COMPRESSED_ISA=0 TWO_STAGE_SHIFT=1 BARREL_SHIFTER=0 TWO_CYCLE_ALU=0}
report_utilization -file utilization.txt
report_timing_summary -file timing.txt
puts FV_SYNTH_COMPLETE
