`timescale 1ns/1ps

module tb_cpu_smoke;
  import fault_v_pkg::*;
  logic clk=0, rst=1;
  always #5 clk=~clk;
  logic req, ready, valid=0, rsp_ready, halted, wb, retire, data_req;
  assign ready = !valid;
  logic [31:0] addr, insn=0, pc, fault_pc, fault_addr, retire_insn, value;
  logic [4:0] rd;
  halt_cause_t cause;
  logic [31:0] words [0:255];
  fault_v_cpu dut(
    .clk(clk), .rst(rst), .imem_req_valid(req), .imem_req_ready(ready),
    .imem_req_addr(addr), .imem_rsp_valid(valid), .imem_rsp_err(1'b0),
    .imem_rsp_data(insn), .imem_rsp_ready(rsp_ready),
    .dmem_req_valid(data_req), .dmem_req_ready(1'b0),
    .dmem_rsp_valid(1'b0), .dmem_rsp_err(1'b0), .dmem_rsp_data(32'b0),
    .halted(halted), .halt_cause(cause), .fault_pc(fault_pc), .fault_addr(fault_addr),
    .retire_valid(retire), .retire_rd_we(wb), .retire_pc(pc),
    .retire_instruction(retire_insn), .retire_rd_data(value), .retire_rd_addr(rd));
  initial begin
    $readmemh("smoke.mem", words);
    repeat(3) @(negedge clk);
    rst=0;
    repeat(2048) @(negedge clk);
    $fatal(1,"bounded CPU smoke timeout");
  end
  always @(posedge clk) if (!rst) begin
    if (data_req) $fatal(1,"unexpected data bus transaction");
    if (valid && rsp_ready) valid <= 0;
    if (req && ready) begin
      if (addr[31:10] != 0 || addr[1:0] != 0) $fatal(1,"unexpected fetch %h",addr);
      insn <= words[addr[9:2]];
      valid <= 1;
    end
    if (retire)
      $display("FV_COMMIT %h %h %h %h %h",pc,retire_insn,rd,wb?value:32'b0,wb);
    if (halted) begin
      $display("FV_HALT %h %h %h",cause,fault_pc,fault_addr);
      $finish;
    end
  end
endmodule
