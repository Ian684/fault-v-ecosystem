set_param general.maxThreads 2
read_verilog -sv {rtl/include/cv32e40p_apu_core_pkg.sv rtl/include/cv32e40p_fpu_pkg.sv rtl/include/cv32e40p_pkg.sv rtl/cv32e40p_if_stage.sv rtl/cv32e40p_cs_registers.sv rtl/cv32e40p_register_file_ff.sv rtl/cv32e40p_load_store_unit.sv rtl/cv32e40p_id_stage.sv rtl/cv32e40p_aligner.sv rtl/cv32e40p_decoder.sv rtl/cv32e40p_compressed_decoder.sv rtl/cv32e40p_fifo.sv rtl/cv32e40p_prefetch_buffer.sv rtl/cv32e40p_hwloop_regs.sv rtl/cv32e40p_mult.sv rtl/cv32e40p_int_controller.sv rtl/cv32e40p_ex_stage.sv rtl/cv32e40p_alu_div.sv rtl/cv32e40p_alu.sv rtl/cv32e40p_ff_one.sv rtl/cv32e40p_popcnt.sv rtl/cv32e40p_apu_disp.sv rtl/cv32e40p_controller.sv rtl/cv32e40p_obi_interface.sv rtl/cv32e40p_prefetch_controller.sv rtl/cv32e40p_sleep_unit.sv rtl/cv32e40p_core.sv rtl/cv32e40p_top.sv cv32e40p_fpga_clock_gate.sv}
read_xdc core.xdc
synth_design -top cv32e40p_top -part xc7z020clg400-1 -mode out_of_context -generic {COREV_PULP=0 COREV_CLUSTER=0 FPU=0 ZFINX=0}
report_utilization -file utilization.txt
report_timing_summary -file timing.txt
puts FV_SYNTH_COMPLETE
