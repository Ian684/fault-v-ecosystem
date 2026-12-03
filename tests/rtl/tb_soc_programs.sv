`timescale 1ns/1ps

module tb_soc_programs #(parameter integer LIFECYCLE=0);
  localparam integer CLKS=16, MAX_BYTES=131072;
  logic clk=0, reset_n=0, uart_rx=1;
  logic [1:0] gpio_in=0;
  wire uart_tx,running,boot_error;
  wire [3:0] gpio_out;
  wire [31:0] debug_status,fault_pc,fault_addr;
  fault_v_asic_top #(.UART_CLKS_PER_BIT(CLKS)) dut(.*);
  always #20 clk=~clk;

  logic [7:0] packets [0:MAX_BYTES-1];
  integer fd, modes, mode, count, bytes, packet_size, cursor, current, fields;
  task automatic send_bit(input logic value);
    uart_rx=value;
    repeat(CLKS) @(negedge clk);
  endtask

  initial forever begin
    logic [7:0] byte_value;
    @(negedge uart_tx);
    repeat(CLKS/2) @(negedge clk);
    if(uart_tx!==0) $fatal(1,"UART start bit");
    for(int i=0;i<8;i++) begin
      repeat(CLKS) @(negedge clk);
      byte_value[i]=uart_tx;
    end
    repeat(CLKS) @(negedge clk);
    if(uart_tx!==1) $fatal(1,"UART stop bit");
    $display("SOC_UART %0d %02h",current,byte_value);
  end

  always @(posedge clk) if(running) begin
    if(dut.u_soc.retire_valid)
      $display("SOC_COMMIT %0d %08h %08h %02h %08h %h",current,
               dut.u_soc.retire_pc,dut.u_soc.retire_instruction,
               dut.u_soc.retire_rd_we ? dut.u_soc.retire_rd_addr : 5'b0,
               dut.u_soc.retire_rd_we ? dut.u_soc.retire_rd_data : 32'b0,dut.u_soc.retire_rd_we);
    for(int port=1;port<=2;port++)
      if(dut.u_soc.m_req_valid[port] && dut.u_soc.m_req_ready[port])
        $display("SOC_JOB %0d %h %h %08h %08h",current,port,dut.u_soc.m_req_write[port],
                 dut.u_soc.m_req_addr[port],dut.u_soc.m_req_write[port] ? dut.u_soc.m_req_wdata[port] : 32'b0);
  end

  task automatic reset_top;
    @(negedge clk); reset_n=0; uart_rx=1;
    repeat(6) @(negedge clk);
    reset_n=1;
    repeat(10) @(negedge clk);
    if(debug_status!==0 || gpio_out!==0 || running!==0 || boot_error!==0
       || dut.u_soc.dma_busy!==0 || dut.u_soc.acc_busy!==0
       || dut.u_soc.m_req_valid[2:1]!==2'b00 || dut.u_soc.arb_pending!==0)
      $fatal(1,"stale interface state after reset");
  endtask

  initial begin
    fd=$fopen("packet_sizes.txt","r");
    if(!fd) $fatal(1,"missing packet list");
    fields=$fscanf(fd,"%d %d",count,bytes);
    if(fields!=2 || count<1 || bytes<14 || bytes>MAX_BYTES) $fatal(1,"packet list header");
    $readmemh("packets.hex",packets,0,bytes-1);
    if(LIFECYCLE) begin
      modes=$fopen("lifecycle_mode.txt","r");
      if(!modes) $fatal(1,"missing lifecycle modes");
    end
    cursor=0;
    for(current=0;current<count;current++) begin
      fields=$fscanf(fd,"%d",packet_size);
      if(fields!=1 || packet_size<14 || cursor+packet_size>bytes) $fatal(1,"packet length");
      mode=0;
      if(LIFECYCLE) begin
        fields=$fscanf(modes,"%d",mode);
        if(fields!=1 || mode<0 || mode>2) $fatal(1,"invalid lifecycle mode");
      end
      reset_top();
      for(int i=0;i<packet_size;i++) begin
        send_bit(0);
        for(int bit_index=0;bit_index<8;bit_index++) send_bit(packets[cursor+i][bit_index]);
        send_bit(1);
      end
      cursor+=packet_size;
      if(mode!=0) begin
        repeat(20000) begin
          @(negedge clk);
          if(dut.u_soc.m_req_valid[mode] && dut.u_soc.m_req_ready[mode]
             && dut.u_soc.m_req_write[mode]==(mode==1)) break;
        end
        if(!dut.u_soc.m_req_valid[mode] || !dut.u_soc.m_req_ready[mode] || debug_status[2]
           || dut.u_soc.m_req_write[mode]!=(mode==1))
          $fatal(1,"the requested in-flight transaction did not occur");
        @(posedge clk); // Allow the observed request to be accepted before reset.
        @(negedge clk);
        if((mode==1 && !dut.u_soc.dma_busy) || (mode==2 && !dut.u_soc.acc_busy))
          $fatal(1,"job unexpectedly completed before reset");
        $display("SOC_ABORT %0d %h",current,mode);
        reset_top();
        continue;
      end
      repeat(10000) begin
        @(negedge clk);
        if(debug_status[2]) break;
      end
      if(LIFECYCLE) begin
        repeat(20000) begin
          @(negedge clk);
          if(!dut.u_soc.dma_busy && !dut.u_soc.acc_busy) break;
        end
        if(dut.u_soc.dma_busy || dut.u_soc.acc_busy) $fatal(1,"job did not drain");
      end
      repeat(CLKS*12) @(negedge clk);
      if(running!==1 || boot_error!==0 || debug_status[2]!==1)
        $fatal(1,"firmware did not reach terminal state");
      $display("SOC_FINAL %0d %08h %08h %08h %01h",current,
               debug_status,fault_pc,fault_addr,gpio_out);
    end
    if(cursor!=bytes) $fatal(1,"unused packet data");
    $fclose(fd);
    if(LIFECYCLE) $fclose(modes);
    $display("SOC_END %0d",count);
    $finish;
  end
  initial begin #2000000000; $fatal(1,"SoC program suite timeout"); end
endmodule
