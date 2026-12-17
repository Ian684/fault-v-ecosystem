`timescale 1ns/1ps

module tb_soc_dma #(parameter integer CLKS=217, RUN_CLKS=25000, TRACE_TIMING=0, TRACE_SCHEDULE=0, TRACE_PROFILE=0, GPIO_BYTES=0, UART_BYTES=1, TRACE_SCRATCH=0);
  logic clk=0, reset_n=0, uart_rx=1;
  logic [1:0] gpio_in=0;
  wire uart_tx,running,boot_error;
  wire [3:0] gpio_out;
  wire [31:0] debug_status,fault_pc,fault_addr;
  fault_v_asic_top #(.UART_CLKS_PER_BIT(CLKS)) dut(.*);
  always #20 clk=~clk;

  logic [7:0] packet [0:16393];
  integer bytes, fd, fields, run_number, commits, rx_count;
  integer gpio_bits=0;
  logic [31:0] stack_min=0, stack_max=0;
  // One bit per byte of v1 scratch SRAM. Count only accepted write lanes.
  logic [4095:0] scratch_written;
  if (TRACE_SCRATCH) begin : scratch_monitor
    always @(posedge clk) begin
      if (!running) scratch_written <= '0;
      else if (dut.u_soc.sp_req_valid && dut.u_soc.sp_req_ready && dut.u_soc.b_req_write)
        for (int lane=0; lane<4; lane++)
          if (dut.u_soc.b_req_wstrb[lane])
            scratch_written[{dut.u_soc.b_req_addr[11:2],lane[1:0]}] <= 1'b1;
    end
  end

  if (GPIO_BYTES>0) begin : data_pins
    logic [7:0] payload [0:GPIO_BYTES-1];
    initial $readmemh("gpio_payload.hex",payload);
    wire [31:0] sp=dut.u_soc.u_cpu.u_regfile.regs[2];
    // Ignore x2 before startup initializes it, then observe every value until halt.
    always @(posedge clk) begin
      if (!running) begin
        stack_min <= 0;
        stack_max <= 0;
      end else if (stack_max!=0 || sp!=0) begin
        if (stack_max==0 || sp<stack_min) stack_min <= sp;
        if (sp>stack_max) stack_max <= sp;
      end
    end
    always @(negedge clk) begin
      if (!running) begin
        gpio_in=0;
        gpio_bits=0;
      end else if (gpio_out[3:1]==3'b100 && gpio_out[0]!=gpio_in[1] && gpio_bits<8*GPIO_BYTES) begin
        gpio_in={gpio_out[0],payload[gpio_bits/8][gpio_bits%8]};
        gpio_bits++;
      end
    end
  end

  if (TRACE_TIMING) begin : timing
    integer cycles=0;
    logic [3:0] previous=0;
    integer retired=0, dot_issues=0, dot_busy=0;
    // Sample accepted work on the active edge. Markers are observed at the next falling edge.
    if (TRACE_PROFILE) begin : profile_events
      always @(posedge clk) if (running) begin
        if (dut.u_soc.retire_valid) begin
          retired++;
          $display("FV_PROFILE_EVENT %0d %0d RETIRE",run_number,cycles+1);
        end
        if (dut.u_soc.u_acc.u_pipe.v1 || dut.u_soc.u_acc.u_pipe.v2 || dut.u_soc.u_acc.u_pipe.v3) begin
          dot_busy++;
          $display("FV_PROFILE_EVENT %0d %0d DOT4_BUSY",run_number,cycles+1);
        end
        if (dut.u_soc.u_acc.pipe_req_valid && dut.u_soc.u_acc.pipe_req_ready) begin
          dot_issues++;
          $display("FV_PROFILE_EVENT %0d %0d DOT4_ISSUE",run_number,cycles+1);
        end
      end
    end
    always @(negedge clk) begin
      cycles++;
      if (!running)
        previous=0;
      else if (gpio_out!=previous) begin
        previous=gpio_out;
        if (gpio_out==1 || gpio_out==2) begin
          $display("FV_TIMING %0d %0d %0d",run_number,gpio_out,cycles);
          if (TRACE_PROFILE)
            $display("FV_PROFILE %0d %0d %0d %0d %0d %0d",run_number,gpio_out,cycles,retired,dot_issues,dot_busy);
        end
        if (TRACE_SCHEDULE && ((gpio_out>=4 && gpio_out<=6) || gpio_out>=8))
          $display("FV_SCHEDULE %0d %0d",run_number,gpio_out);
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
    if(GPIO_BYTES==0 && dut.u_soc.dmem_req_valid && dut.u_soc.dmem_req_ready &&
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
    for (int boot_index=0;boot_index<2;boot_index++) begin
      run_number=boot_index;
      @(negedge clk);
      if(boot_index==1) reboot();
      rx_count=0; commits=0;
      send_frame(0);
      repeat (RUN_CLKS) begin
        @(negedge clk);
        if (debug_status[2] && rx_count==UART_BYTES) break;
      end
      repeat(CLKS*11) @(negedge clk);
      if(running!==1 || boot_error!==0 || rx_count!=UART_BYTES || commits==0 || debug_status[2]!==1)
        $fatal(1,"firmware did not produce a valid terminal state");
      if(GPIO_BYTES>0) begin
        if(gpio_bits!=8*GPIO_BYTES) $fatal(1,"GPIO stream ended at bit %0d",gpio_bits);
        $display("FV_GPIO_FEED %0d %0d",run_number,gpio_bits);
        $display("FV_STACK_RANGE %0d %08h %08h",run_number,stack_min,stack_max);
        if (TRACE_SCRATCH) $display("FV_SCRATCH %0d %h",run_number,scratch_written);
      end
      $display("FV_FINAL %0d %08h %08h %08h %01h %0d",run_number,debug_status,fault_pc,fault_addr,gpio_out,commits);
    end
    $display("FV_SOC_DONE");
    $finish;
  end
  localparam time LIMIT_NS = GPIO_BYTES>0 ? 64'd80*(RUN_CLKS + 245910*CLKS + 5000) : 64'd2000000000;
  initial begin #(LIMIT_NS); $fatal(1,"SoC simulation timeout"); end
endmodule
