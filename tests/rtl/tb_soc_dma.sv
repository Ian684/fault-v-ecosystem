`timescale 1ns/1ps

module tb_soc_dma #(parameter integer CLKS=217, RUN_CLKS=25000, TRACE_TIMING=0);
  logic clk=0, reset_n=0, uart_rx=1;
  logic [1:0] gpio_in=0;
  wire uart_tx,running,boot_error;
  wire [3:0] gpio_out;
  wire [31:0] debug_status,fault_pc,fault_addr;
  fault_v_asic_top #(.UART_CLKS_PER_BIT(CLKS)) dut(.*);
  always #20 clk=~clk;

  logic [7:0] packet [0:16393];
  integer bytes, fd, fields, run_number, commits, rx_count;

  if (TRACE_TIMING) begin : timing
    integer cycles=0;
    logic [3:0] previous=0;
    always @(negedge clk) begin
      cycles++;
      if (!running)
        previous=0;
      else if (gpio_out!=previous) begin
        previous=gpio_out;
        if (gpio_out==1 || gpio_out==2)
          $display("FV_TIMING %0d %0d %0d",run_number,gpio_out,cycles);
      end
    end
  end

  task automatic send_bit(input logic value);
    uart_rx=value;
    repeat(CLKS) @(negedge clk);
  endtask
  task automatic reboot;
    @(negedge clk); reset_n=0; uart_rx=1;
    repeat(6) @(negedge clk);
    reset_n=1;
    repeat(10) @(negedge clk);
  endtask
  task automatic send_frame(input bit bad_crc);
    logic [7:0] value;
    for (int byte_index=0;byte_index<bytes;byte_index++) begin
      value=packet[byte_index];
      if (bad_crc && byte_index==bytes-1) value ^= 8'h01;
      send_bit(0);
      for(int bit_index=0;bit_index<8;bit_index++) send_bit(value[bit_index]);
      send_bit(1);
    end
  endtask

  initial forever begin
    logic [7:0] value;
    @(negedge uart_tx);
    repeat(CLKS/2) @(negedge clk);
    if(uart_tx!==0) $fatal(1,"false UART start");
    for(int i=0;i<8;i++) begin repeat(CLKS) @(negedge clk); value[i]=uart_tx; end
    repeat(CLKS) @(negedge clk);
    if(uart_tx!==1) $fatal(1,"UART stop framing");
    rx_count++;
    $display("FV_UART %0d %02h",run_number,value);
  end

  always @(posedge clk) if (running) begin
    if(dut.u_soc.retire_valid) commits++;
    if(dut.u_soc.m_req_valid[1] && dut.u_soc.m_req_ready[1]) begin
      if(dut.u_soc.m_req_write[1])
        $display("FV_DMA_WRITE %0d %08h %08h",run_number,dut.u_soc.m_req_addr[1],dut.u_soc.m_req_wdata[1]);
      else
        $display("FV_DMA_READ %0d %08h",run_number,dut.u_soc.m_req_addr[1]);
    end
    if(dut.u_soc.m_req_valid[2] && dut.u_soc.m_req_ready[2]) begin
      if(dut.u_soc.m_req_write[2])
        $display("FV_ACC_WRITE %0d %08h %08h",run_number,dut.u_soc.m_req_addr[2],dut.u_soc.m_req_wdata[2]);
      else
        $display("FV_ACC_READ %0d %08h",run_number,dut.u_soc.m_req_addr[2]);
    end
    if(dut.u_soc.m_rsp_valid[2] && dut.u_soc.m_rsp_ready[2] && dut.u_soc.m_rsp_err[2])
      $fatal(1,"accelerator memory error");
    if(dut.u_soc.m_rsp_valid[1] && dut.u_soc.m_rsp_ready[1] && dut.u_soc.m_rsp_err[1])
      $fatal(1,"DMA memory error");
    if(dut.u_soc.dmem_req_valid && dut.u_soc.dmem_req_ready &&
       dut.u_soc.dmem_req_write && dut.u_soc.dmem_req_addr>=32'h10003c00 &&
       dut.u_soc.dmem_req_addr<32'h10004000)
      $display("FV_STACK %0d %08h %08h",run_number,dut.u_soc.dmem_req_addr,dut.u_soc.dmem_req_wdata);
  end
  initial begin
    fd=$fopen("packet_size.txt","r");
    if (!fd) $fatal(1,"missing packet size");
    fields=$fscanf(fd,"%d",bytes);
    $fclose(fd);
    if(fields!=1 || bytes<14 || bytes>16394) $fatal(1,"bad packet size");
    $readmemh("packet.hex",packet,0,bytes-1);
    run_number=-1;
    rx_count=0;
    commits=0;
    reboot();
    send_frame(1);
    repeat(4098) @(negedge clk);
    if(boot_error!==1 || running!==0 || commits!=0 || rx_count!=0 ||
       dut.u_soc.imem_req_valid!==0 || debug_status!==0 || gpio_out!==0)
      $fatal(1,"corrupt image was not held in reset");
    $display("FV_BAD_CRC");
    for (run_number=0;run_number<2;run_number++) begin
      if(run_number==1) reboot();
      rx_count=0; commits=0;
      send_frame(0);
      repeat (RUN_CLKS) begin
        @(negedge clk);
        if (debug_status[2] && rx_count!=0) break;
      end
      repeat(CLKS*11) @(negedge clk);
      if(running!==1 || boot_error!==0 || rx_count!=1 || commits==0 || debug_status[2]!==1)
        $fatal(1,"firmware did not produce a valid terminal state");
      $display("FV_FINAL %0d %08h %08h %08h %01h %0d",run_number,debug_status,fault_pc,fault_addr,gpio_out,commits);
    end
    $display("FV_SOC_DONE");
    $finish;
  end
  initial begin #2000000000; $fatal(1,"SoC simulation timeout"); end
endmodule
