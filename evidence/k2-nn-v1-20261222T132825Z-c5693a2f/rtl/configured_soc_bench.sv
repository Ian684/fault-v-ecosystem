module configured_soc_bench;
  tb_soc_dma #(.CLKS(16), .RUN_CLKS(180000), .TRACE_TIMING(1), .TRACE_SCHEDULE(0), .GPIO_BYTES(0), .UART_BYTES(1), .TRACE_SCRATCH(0), .TRACE_PROFILE(0)) test();
endmodule
