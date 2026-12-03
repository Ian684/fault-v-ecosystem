module configured_soc_bench;
  tb_soc_dma #(.CLKS(16), .RUN_CLKS(180000), .TRACE_TIMING(0)) test();
endmodule
