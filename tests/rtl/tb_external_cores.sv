`timescale 1ns/1ps

module signature_checker(input logic clk, resetn, write_access,
                         input logic [31:0] addr, value, input logic [3:0] mask);
  integer seen=0;
  always @(posedge clk) if (resetn && write_access) begin
    if (mask!==4'hf || addr!==(32'h10000000 + 4*seen))
      $fatal(1,"unexpected signature store address=%h mask=%h",addr,mask);
    $display("FV_SIGNATURE %h %h",addr,value);
    seen++;
    if(seen==3) $finish;
  end
  initial begin #50000; $fatal(1,"external core smoke timeout"); end
endmodule

module tb_picorv32;
  logic clk=0, resetn=0;
  wire trap, valid, instr;
  wire [3:0] mask;
  wire [31:0] addr, value;
  logic [31:0] image[0:255];
  always #5 clk=~clk;
  initial begin $readmemh("rv32im.mem",image); repeat(5) @(negedge clk); resetn=1; end
  picorv32 #(.ENABLE_MUL(1), .ENABLE_DIV(1), .ENABLE_IRQ(0), .COMPRESSED_ISA(0))
    dut(.clk(clk), .resetn(resetn), .trap(trap), .mem_valid(valid), .mem_instr(instr),
        .mem_ready(valid), .mem_addr(addr), .mem_wdata(value), .mem_wstrb(mask),
        .mem_rdata(image[addr[9:2]]), .irq(32'b0), .pcpi_wr(1'b0), .pcpi_rd(32'b0),
        .pcpi_wait(1'b0), .pcpi_ready(1'b0));
  always @(posedge clk) if (resetn && trap) $fatal(1,"PicoRV32 trapped");
  signature_checker checker_i(clk, resetn, valid && !instr && |mask, addr, value, mask);
endmodule

module tb_cv32e40p;
  logic clk=0, resetn=0, irvalid=0, drvalid=0;
  wire ireq, dreq, dwe;
  wire [31:0] iaddr, daddr, value;
  wire [3:0] mask;
  logic [31:0] image[0:255], irdata=0;
  always #5 clk=~clk;
  initial begin $readmemh("rv32im.mem",image); repeat(5) @(negedge clk); resetn=1; end
  always @(posedge clk) begin
    irvalid <= resetn && ireq;
    drvalid <= resetn && dreq;
    if (ireq) irdata <= image[iaddr[9:2]];
  end
  cv32e40p_top #(.COREV_PULP(1),.COREV_CLUSTER(0),.FPU(0),.ZFINX(0))
    dut(.clk_i(clk), .rst_ni(resetn), .pulp_clock_en_i(1'b0), .scan_cg_en_i(1'b0),
        .boot_addr_i(32'b0), .mtvec_addr_i(32'b0), .dm_halt_addr_i(32'b0),
        .hart_id_i(32'b0), .dm_exception_addr_i(32'b0), .instr_req_o(ireq),
        .instr_gnt_i(ireq), .instr_rvalid_i(irvalid), .instr_addr_o(iaddr), .instr_rdata_i(irdata),
        .data_req_o(dreq), .data_gnt_i(dreq), .data_rvalid_i(drvalid), .data_we_o(dwe),
        .data_be_o(mask), .data_addr_o(daddr), .data_wdata_o(value), .data_rdata_i(32'b0),
        .irq_i(32'b0), .debug_req_i(1'b0), .fetch_enable_i(1'b1));
  signature_checker checker_i(clk, resetn, dreq && dwe, daddr, value, mask);
endmodule
