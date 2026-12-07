module configured_soc_bench;
  tb_soc_dma #(.CLKS(16), .RUN_CLKS(25000), .TRACE_TIMING(0), .GPIO_BYTES(0)) test();
endmodule
