# Bitstream of one LAB04 shell for the PYNQ-Z2: PS7 -> M_AXI_GP0 -> AXI interconnect -> lab04_shell_top, one clock (FCLK0).
# The block design follows fpga/g8_board/build.tcl of the hardware repository; ps_preset.tcl is that file, unchanged.
#   vivado -mode batch -source build.tcl -tclargs <name> <MHz> <define> <tag as a number>    (in the build folder)
# files.txt lists the sources, packages first. A failed check does not stop the build: result.txt says what holds.
lassign $argv name mhz define tag
set_param general.maxThreads 2
set files [split [string trim [read [set fh [open files.txt]]]] "\n"]; close $fh

create_project $name p -part xc7z020clg400-1 -force
set_property target_language Verilog [current_project]
add_files $files
set_property file_type SystemVerilog [get_files *.sv]
if {[llength [glob -nocomplain -type d include]]} { set_property include_dirs [file normalize include] [current_fileset] }
set_property verilog_define $define [current_fileset]
update_compile_order -fileset sources_1

create_bd_design board
set ps [create_bd_cell -type ip -vlnv xilinx.com:ip:processing_system7:5.5 ps7]
source ps_preset.tcl
set filtered {}
set props [list_property $ps]
foreach {key value} $ps_preset {
  if {[lsearch -exact $props $key] >= 0 && ![regexp {CONFIG.PCW_[MS]_AXI_.*_FREQMHZ|CONFIG.PCW_NUM_F2P_INTR_INPUTS|CONFIG.PCW_ACT_} $key]} {
    lappend filtered $key $value
  }
}
set_property -dict $filtered $ps
set_property -dict [list CONFIG.PCW_USE_M_AXI_GP0 1 CONFIG.PCW_USE_M_AXI_GP1 0 CONFIG.PCW_USE_S_AXI_GP0 0 \
  CONFIG.PCW_USE_S_AXI_GP1 0 CONFIG.PCW_USE_S_AXI_HP0 0 CONFIG.PCW_USE_S_AXI_HP1 0 CONFIG.PCW_USE_S_AXI_HP2 0 \
  CONFIG.PCW_USE_S_AXI_HP3 0 CONFIG.PCW_USE_S_AXI_ACP 0 CONFIG.PCW_FPGA0_PERIPHERAL_FREQMHZ $mhz \
  CONFIG.PCW_EN_CLK0_PORT 1 CONFIG.PCW_EN_CLK1_PORT 0 CONFIG.PCW_EN_CLK2_PORT 0 CONFIG.PCW_EN_CLK3_PORT 0 \
  CONFIG.PCW_EN_RST0_PORT 1] $ps
make_bd_intf_pins_external [get_bd_intf_pins ps7/DDR]
make_bd_intf_pins_external [get_bd_intf_pins ps7/FIXED_IO]
set bus [create_bd_cell -type ip -vlnv xilinx.com:ip:axi_interconnect:2.1 axi_bus]
set_property CONFIG.NUM_MI 1 $bus
create_bd_cell -type ip -vlnv xilinx.com:ip:proc_sys_reset:5.0 fabric_reset
set_property CONFIG.CONST_VAL 1 [create_bd_cell -type ip -vlnv xilinx.com:ip:xlconstant:1.1 constant_one]
set_property CONFIG.TAG $tag [create_bd_cell -type module -reference lab04_shell_top shell]
connect_bd_intf_net [get_bd_intf_pins ps7/M_AXI_GP0] [get_bd_intf_pins axi_bus/S00_AXI]
connect_bd_intf_net [get_bd_intf_pins axi_bus/M00_AXI] [get_bd_intf_pins shell/S_AXI]
connect_bd_net [get_bd_pins ps7/FCLK_CLK0] [get_bd_pins ps7/M_AXI_GP0_ACLK] [get_bd_pins axi_bus/ACLK] \
  [get_bd_pins axi_bus/S00_ACLK] [get_bd_pins axi_bus/M00_ACLK] [get_bd_pins fabric_reset/slowest_sync_clk] [get_bd_pins shell/clk]
connect_bd_net [get_bd_pins ps7/FCLK_RESET0_N] [get_bd_pins fabric_reset/ext_reset_in]
connect_bd_net [get_bd_pins constant_one/dout] [get_bd_pins fabric_reset/dcm_locked]
connect_bd_net [get_bd_pins fabric_reset/interconnect_aresetn] [get_bd_pins axi_bus/ARESETN]
connect_bd_net [get_bd_pins fabric_reset/peripheral_aresetn] [get_bd_pins axi_bus/S00_ARESETN] \
  [get_bd_pins axi_bus/M00_ARESETN] [get_bd_pins shell/resetn]
assign_bd_address -offset 0x43C00000 -range 64K -target_address_space [get_bd_addr_spaces ps7/Data] [get_bd_addr_segs shell/S_AXI/reg0]
validate_bd_design
save_bd_design
set_property synth_checkpoint_mode None [get_files board.bd]   ;# one synthesis run instead of one for each block
generate_target all [get_files board.bd]
make_wrapper -files [get_files board.bd] -top
add_files [glob p/$name.gen/sources_1/bd/board/hdl/board_wrapper.v]
set_property top board_wrapper [current_fileset]
update_compile_order -fileset sources_1
set actual [get_property CONFIG.PCW_ACT_FPGA0_PERIPHERAL_FREQMHZ $ps]

set_property STEPS.SYNTH_DESIGN.TCL.PRE [file normalize one_process.tcl] [get_runs synth_1]
launch_runs synth_1 -jobs 1
wait_on_run synth_1
if {[get_property PROGRESS [get_runs synth_1]] ne "100%"} { error "synthesis failed" }
set_property STEPS.WRITE_BITSTREAM.TCL.PRE [file normalize compress.tcl] [get_runs impl_1]
launch_runs impl_1 -to_step write_bitstream -jobs 1
wait_on_run impl_1
if {[get_property PROGRESS [get_runs impl_1]] ne "100%"} { error "implementation failed" }

open_run impl_1
report_timing_summary -delay_type min_max -report_unconstrained -max_paths 3 -file timing.rpt
check_timing -verbose -file check_timing.rpt
report_drc -file drc.rpt
report_route_status -file route.rpt
report_utilization -file util.rpt
report_utilization -hierarchical -hierarchical_depth 6 -file util_hier.rpt
set errors 0
foreach v [get_drc_violations -quiet] { if {[get_property SEVERITY $v] in {Error {Critical Warning}}} { incr errors } }
set fh [open result.txt w]
puts $fh "name $name\nrequested_mhz $mhz\nactual_mhz $actual\ntag $tag\ndefine $define"
puts $fh "wns [get_property SLACK [get_timing_paths -delay_type max -max_paths 1]]"
puts $fh "whs [get_property SLACK [get_timing_paths -delay_type min -max_paths 1]]"
puts $fh "drc_errors $errors\nvivado [version -short]"
close $fh
file copy -force p/$name.runs/impl_1/board_wrapper.bit $name.bit
file copy -force p/$name.gen/sources_1/bd/board/hw_handoff/board.hwh $name.hwh
puts "LAB04_BUILD_COMPLETE"
