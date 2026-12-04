open_vcd waveform.vcd
log_vcd { /tb_soc_dma/gpio_out /tb_soc_dma/debug_status /tb_soc_dma/running /tb_soc_dma/boot_error }
run all
close_vcd
quit
