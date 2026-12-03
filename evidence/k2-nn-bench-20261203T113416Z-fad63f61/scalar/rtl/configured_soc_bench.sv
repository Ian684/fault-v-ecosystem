module configured_soc_bench;
  tb_soc_dma #(.CLKS(16), .RUN_CLKS(1800000), .TRACE_TIMING(1)) test();
endmodule
