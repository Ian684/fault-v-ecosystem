open_vcd waveform.vcd
log_vcd { /configured_soc_bench/test/gpio_out /configured_soc_bench/test/debug_status /configured_soc_bench/test/running /configured_soc_bench/test/boot_error }
run all
close_vcd
quit
