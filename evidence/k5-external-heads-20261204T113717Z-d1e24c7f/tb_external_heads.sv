`timescale 1ns/1ps

module head_memory(input logic clk, resetn,
    input logic ireq, dreq, dwe, input logic [31:0] iaddr, daddr, value,
    input logic [3:0] mask, output logic iresponse, dresponse,
    output logic [31:0] idata, ddata);
  logic [31:0] imem[0:4095], dmem[0:4095];
  integer cycles=0, first=-1, samples=0;
  logic done_marker=0, uart_marker=0;

  initial $readmemh("firmware.mem", imem);

  always @(posedge clk) begin
    iresponse <= resetn && ireq;
    dresponse <= resetn && dreq;
    if (!resetn) begin
      idata <= 0;
      ddata <= 0;
    end else begin
      cycles <= cycles + 1;
      if (cycles >= 1000000) $fatal(1,"firmware did not complete");
      if (ireq) begin
        if (iaddr[31:14] != 0 || iaddr[1:0] != 0) $fatal(1,"bad fetch %h",iaddr);
        idata <= imem[iaddr[13:2]];
      end
      if (dreq) begin
        if (daddr[31:14] == (32'h10000000 >> 14)) begin
          if (dwe) begin
            for (integer lane=0; lane<4; lane++)
              if (mask[lane]) dmem[daddr[13:2]][8*lane+:8] <= value[8*lane+:8];
          end else ddata <= dmem[daddr[13:2]];
        end else if (dwe && mask == 4'hf) begin
          case (daddr)
            32'h20000200: begin
              if (value == 1 && first == -1 && !done_marker) first <= cycles;
              else if (value == 2 && first >= 0) begin
                $display("FV_KERNEL %0d %0d", samples, cycles-first);
                first <= -1;
                samples <= samples + 1;
              end else if (value == 7 && samples == 2 && first == -1) done_marker <= 1;
              else $fatal(1,"unexpected GPIO write %h", value);
            end
            32'h20000100: begin
              if (!done_marker || value != 67) $fatal(1,"unexpected UART result %h", value);
              uart_marker <= 1;
            end
            32'h20000000: begin
              if (!uart_marker || value != 1) $fatal(1,"ONNX output check failed %h", value);
              $display("FV_HEAD_PASS %0d %0d", samples, cycles);
              $finish;
            end
            default: $fatal(1,"unexpected store %h", daddr);
          endcase
        end else $fatal(1,"bad data access %h", daddr);
      end
    end
  end
endmodule

module tb_picorv32_head;
  logic clk=0, resetn=0, pending=0;
  wire trap, valid, instr, iresp, dresp;
  wire [3:0] mask;
  wire [31:0] addr, value, idata, ddata;
  always #5 clk=~clk;
  initial begin repeat(5) @(negedge clk); resetn=1; end
  always @(posedge clk) begin
    pending <= resetn && valid && !pending;
    if (resetn && trap) $fatal(1,"PicoRV32 trapped before reporting completion");
  end
  picorv32 #(.ENABLE_MUL(1), .ENABLE_DIV(1), .ENABLE_IRQ(0), .COMPRESSED_ISA(0),
             .PROGADDR_RESET(0))
    dut(.clk(clk), .resetn(resetn), .trap(trap), .mem_valid(valid), .mem_instr(instr),
        .mem_ready(iresp || dresp), .mem_addr(addr), .mem_wdata(value), .mem_wstrb(mask),
        .mem_rdata(iresp ? idata : ddata), .irq(32'b0), .pcpi_wr(1'b0), .pcpi_rd(32'b0),
        .pcpi_wait(1'b0), .pcpi_ready(1'b0));
  head_memory memory(clk, resetn, valid && instr && !pending, valid && !instr && !pending,
                     |mask, addr, addr, value, mask, iresp, dresp, idata, ddata);
endmodule

module tb_cv32e40p_head;
  logic clk=0, resetn=0;
  wire ireq, dreq, dwe, iresp, dresp;
  wire [31:0] iaddr, daddr, value, idata, ddata;
  wire [3:0] mask;
  always #5 clk=~clk;
  initial begin repeat(5) @(negedge clk); resetn=1; end
  cv32e40p_top #(.COREV_PULP(0), .COREV_CLUSTER(0), .FPU(0), .ZFINX(0))
    dut(.clk_i(clk), .rst_ni(resetn), .pulp_clock_en_i(1'b0), .scan_cg_en_i(1'b0),
        .boot_addr_i(32'b0), .mtvec_addr_i(32'b0), .dm_halt_addr_i(32'b0),
        .hart_id_i(32'b0), .dm_exception_addr_i(32'b0), .instr_req_o(ireq),
        .instr_gnt_i(ireq), .instr_rvalid_i(iresp), .instr_addr_o(iaddr), .instr_rdata_i(idata),
        .data_req_o(dreq), .data_gnt_i(dreq), .data_rvalid_i(dresp), .data_we_o(dwe),
        .data_be_o(mask), .data_addr_o(daddr), .data_wdata_o(value), .data_rdata_i(ddata),
        .irq_i(32'b0), .debug_req_i(1'b0), .fetch_enable_i(1'b1));
  head_memory memory(clk, resetn, ireq, dreq, dwe, iaddr, daddr, value, mask,
                     iresp, dresp, idata, ddata);
endmodule
