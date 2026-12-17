module configured_soc_bench;
  tb_soc_dma #(.CLKS(16), .RUN_CLKS(600000000), .TRACE_TIMING(1), .TRACE_SCHEDULE(0), .GPIO_BYTES(11100), .UART_BYTES(14), .TRACE_SCRATCH(1), .TRACE_PROFILE(0)) test();
endmodule
