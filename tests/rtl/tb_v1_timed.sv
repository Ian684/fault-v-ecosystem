`timescale 1ns/1ps

// Boots the image in packet.hex over UART and folds every retirement (cycle, pc, instruction, destination, value) into
// a hash. Cycle 1 is the clock edge that accepts the first instruction fetch. tests/run_v1_timed.py computes the same
// hash from the clocked FaultSim. One build serves all programs: sizes come from plusargs.
module tb_v1_timed;
  localparam integer CLKS=16;
  logic clk=0, reset_n=0, uart_rx=1;
  logic [1:0] gpio_in=0;
  wire uart_tx,running,boot_error;
  wire [3:0] gpio_out;
  wire [31:0] debug_status,fault_pc,fault_addr;
  fault_v_asic_top #(.UART_CLKS_PER_BIT(CLKS)) dut(.*);
  always #20 clk=~clk;

  logic [7:0] packet [0:16393];
  logic [7:0] payload [0:32767];
  integer packet_bytes, gpio_bytes, uart_bytes, boots, step, run_clks;
  integer boot, rx_count, gpio_bits=0;

  function automatic logic [63:0] mix(input logic [63:0] hash, input logic [31:0] word);
    return (hash^{32'b0,word})*64'h00000100000001b3;
  endfunction

  logic [31:0] cycle, last, retired, dma_requests, dot4_requests;
  logic [63:0] hash, next_hash;
  logic [3:0] gpio_before;
  assign next_hash=mix(mix(mix(mix(mix(hash,cycle+1),dut.u_soc.retire_pc),dut.u_soc.retire_instruction),
                       {27'b0,dut.u_soc.retire_rd_addr}),dut.u_soc.retire_rd_data);
  always @(posedge clk)
    if (!running) begin
      cycle<=0; last<=0; retired<=0; dma_requests<=0; dot4_requests<=0;
      hash<=64'hcbf29ce484222325;
      gpio_before<=0;
    end else begin
      if (cycle!=0 || (dut.u_soc.imem_req_valid && dut.u_soc.imem_req_ready)) cycle<=cycle+1;
      if (dut.u_soc.m_req_valid[1] && dut.u_soc.m_req_ready[1]) dma_requests<=dma_requests+1;
      if (dut.u_soc.m_req_valid[2] && dut.u_soc.m_req_ready[2]) dot4_requests<=dot4_requests+1;
      if (dut.u_soc.retire_valid) begin
        hash<=next_hash;
        last<=cycle+1;
        retired<=retired+1;
        if ((retired+1)%step==0) $display("FV_STEP %0d %0d %0d %016h",boot,retired+1,cycle+1,next_hash);
      end
      // The lab input flips the request line (8, 9) once per bit. Only the other values are marks.
      gpio_before<=gpio_out;
      if (gpio_out!=gpio_before && !gpio_out[3]) $display("FV_MARK %0d %0d %0d",boot,gpio_out,cycle);
    end

  always @(negedge clk)
    if (!running) begin
      gpio_in=0;
      gpio_bits=0;
    end else if (gpio_out[3:1]==3'b100 && gpio_out[0]!=gpio_in[1] && gpio_bits<8*gpio_bytes) begin
      gpio_in={gpio_out[0],payload[gpio_bits/8][gpio_bits%8]};
      gpio_bits++;
    end

  initial forever begin
    logic [7:0] value;
    do @(negedge uart_tx); while (!reset_n || !running);     // before that the registers hold random start values
    repeat(CLKS/2) @(negedge clk);
    if (uart_tx!==0) $fatal(1,"false UART start");
    for (int i=0;i<8;i++) begin repeat(CLKS) @(negedge clk); value[i]=uart_tx; end
    repeat(CLKS) @(negedge clk);
    if (uart_tx!==1) $fatal(1,"UART stop framing");
    rx_count++;
    $display("FV_UART %0d %02h",boot,value);
  end

  task automatic send_bit(input logic value);
    uart_rx=value;
    repeat(CLKS) @(negedge clk);
  endtask

  initial begin
    if (!$value$plusargs("packet=%d",packet_bytes) || !$value$plusargs("gpio=%d",gpio_bytes) ||
        !$value$plusargs("uart=%d",uart_bytes) || !$value$plusargs("boots=%d",boots) ||
        !$value$plusargs("step=%d",step) || !$value$plusargs("clocks=%d",run_clks))
      $fatal(1,"missing plusargs");
    $readmemh("packet.hex",packet,0,packet_bytes-1);
    if (gpio_bytes>0) $readmemh("gpio_payload.hex",payload,0,gpio_bytes-1);
    for (boot=0;boot<boots;boot++) begin
      @(negedge clk); reset_n=0; uart_rx=1; rx_count=0;
      repeat(6) @(negedge clk);
      reset_n=1;
      repeat(10) @(negedge clk);
      for (int index=0;index<packet_bytes;index++) begin
        send_bit(0);
        for (int i=0;i<8;i++) send_bit(packet[index][i]);
        send_bit(1);
      end
      repeat(run_clks) begin
        @(negedge clk);
        if (debug_status[2] && rx_count==uart_bytes) break;
      end
      repeat(CLKS*11) @(negedge clk);
      if (!running || boot_error || !debug_status[2] || rx_count!=uart_bytes || gpio_bits!=8*gpio_bytes)
        $fatal(1,"no valid end: running %b, status %08h, %0d UART bytes, %0d GPIO bits",running,debug_status,rx_count,gpio_bits);
      $display("FV_END %0d %0d %0d %016h %08h %08h %08h %0h %0d %0d",boot,retired,last,hash,debug_status,fault_pc,
               fault_addr,gpio_out,dma_requests,dot4_requests);
    end
    $display("FV_TIMED_DONE");
    $finish;
  end
endmodule
