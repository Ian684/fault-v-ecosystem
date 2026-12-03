`timescale 1ns/1ps

module tb_cpu_directed;
  import fault_v_pkg::*;
  logic clk=0, rst=1;
  always #5 clk=~clk;
  wire iq, ir_ready, dq, dr_ready, dwrite, retire, wb, halted;
  logic i_valid=0, i_err=0, d_valid=0, d_err=0;
  logic [31:0] iw=0, dw=0;
  wire [31:0] ia, da, dvalue, fault_pc, fault_addr, pc, insn, value;
  wire [3:0] mask;
  wire [4:0] rd;
  halt_cause_t cause;
  logic [31:0] words[0:16383], lengths[0:255];
  logic [31:0] ram[0:3];
  integer case_id, case_count, fd;
  wire valid_da = da>=32'h10000000 && da<32'h10000010;
  wire valid_ia = ia[1:0]==0 && (ia>>2)<lengths[case_id];
  fault_v_cpu dut(
    .clk(clk),.rst(rst),.imem_req_valid(iq),.imem_req_ready(!i_valid),
    .imem_req_addr(ia),.imem_rsp_valid(i_valid),.imem_rsp_err(i_err),
    .imem_rsp_data(iw),.imem_rsp_ready(ir_ready),
    .dmem_req_valid(dq),.dmem_req_ready(!d_valid),.dmem_req_write(dwrite),
    .dmem_req_addr(da),.dmem_req_wdata(dvalue),.dmem_req_wstrb(mask),
    .dmem_rsp_valid(d_valid),.dmem_rsp_err(d_err),.dmem_rsp_data(dw),.dmem_rsp_ready(dr_ready),
    .halted(halted),.halt_cause(cause),.fault_pc(fault_pc),.fault_addr(fault_addr),
    .retire_valid(retire),.retire_rd_we(wb),.retire_pc(pc),.retire_instruction(insn),
    .retire_rd_data(value),.retire_rd_addr(rd));
  initial begin
    fd=$fopen("count.txt","r");
    if(!fd) $fatal(1,"missing case count");
    if($fscanf(fd,"%d",case_count)!=1 || case_count<1 || case_count>256) $fatal(1,"bad case count");
    $fclose(fd);
    $readmemh("programs.mem",words,0,case_count*64-1);
    $readmemh("lengths.mem",lengths,0,case_count-1);
    for(case_id=0;case_id<case_count;case_id++) begin
      repeat(3) @(negedge clk);
      rst=0;
      repeat(2048) begin @(negedge clk); if(halted) break; end
      if(!halted) $fatal(1,"case %0d timed out",case_id);
      $display("FV_HALT %0d %h %h %h",case_id,cause,fault_pc,fault_addr);
      rst=1;
    end
    $display("FV_DIRECTED %0d",case_count);
    $finish;
  end
  always @(posedge clk) begin
    if(rst) begin
      i_valid<=0; i_err<=0; d_valid<=0; d_err<=0;
      ram[0]<=32'h80ff7f01; ram[1]<=32'h12345678; ram[2]<=32'haaaaaaaa; ram[3]<=0;
    end else begin
      if(i_valid && ir_ready) i_valid<=0;
      if(iq && !i_valid) begin
        i_valid<=1; i_err<=!valid_ia;
        if(valid_ia) iw<=words[case_id*64+ia[7:2]];
      end
      if(d_valid && dr_ready) d_valid<=0;
      if(dq && !d_valid) begin
        d_valid<=1; d_err<=!valid_da;
        if(valid_da && dwrite) begin
          for(int byte_id=0;byte_id<4;byte_id++) if(mask[byte_id])
            ram[da[3:2]][byte_id*8+:8]<=dvalue[byte_id*8+:8];
          $display("FV_WRITE %0d %h %h %h",case_id,da,dvalue,mask);
        end else if(valid_da) dw<=ram[da[3:2]];
      end
      if(retire) $display("FV_COMMIT %0d %h %h %h %h %h",case_id,pc,insn,rd,value,wb);
    end
  end
endmodule
