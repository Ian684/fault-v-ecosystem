module configured_soc_bench;
  tb_soc_dma #(.CLKS(16), .RUN_CLKS(600000000), .TRACE_TIMING(1), .TRACE_SCHEDULE(0), .GPIO_BYTES(15592), .UART_BYTES(42), .TRACE_SCRATCH(1), .TRACE_PROFILE(0)) test();
endmodule
