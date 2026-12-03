`timescale 1ns/1ps

module tb_uart_boot;
  localparam CLKS=217;
  logic clk=0, rst=1, rx=1, running, boot_error, boot_valid;
  logic [31:0] addr, data;
  logic [3:0] mask;
  logic [31:0] captured [0:4095], expected [0:4095];
  logic [7:0] packet[0:16393];
  integer length, size_file;
  always #5 clk=~clk;
  fault_v_loader #(.CLKS_PER_BIT(CLKS)) dut (
    .clk(clk),.rst(rst),.rx(rx),.running(running),.boot_error(boot_error),
    .boot_valid(boot_valid),.boot_addr(addr),.boot_wdata(data),.boot_wstrb(mask),.boot_ready(1'b1));
  always @(posedge clk) if (boot_valid) begin
    if (mask!==4'hf || addr>=16384 || addr[1:0]!==0)
      $fatal(1,"illegal IMEM write %h %h",addr,mask);
    captured[addr[13:2]] <= data;
  end
  task automatic send_bit(input logic value);
    rx=value;
    repeat(CLKS) @(negedge clk);
  endtask
  task automatic send_packet(input logic corrupt_crc);
    logic [7:0] value;
    for(int j=0;j<length;j++) begin
      value=packet[j];
      if(corrupt_crc && j==length-1) value^=8'h01;
      send_bit(0);
      for(int i=0;i<8;i++) send_bit(value[i]);
      send_bit(1);
    end
  endtask
  initial begin
    size_file=$fopen("packet_size.txt","r");
    if(!size_file) $fatal(1,"missing packet size");
    if($fscanf(size_file,"%d",length)!=1 || length<14 || length>16394)
      $fatal(1,"invalid packet length");
    $fclose(size_file);
    $readmemh("packet.hex",packet,0,length-1);
    $readmemh("expected.hex",expected);
    repeat(3) @(negedge clk);
    rst=0;
    send_packet(1);
    repeat(8) @(negedge clk);
    if (running!==0 || boot_error!==1) $fatal(1,"corrupt CRC did not stop boot");
    $display("FV_CRC_REJECTED");
    send_packet(0);
    repeat(4098) @(negedge clk);
    if(running!==1 || boot_error!==0) $fatal(1,"valid frame did not complete boot");
    for(int i=0;i<4096;i++) if(captured[i]!==expected[i])
      $fatal(1,"IMEM mismatch word=%0d expected=%h actual=%h",i,expected[i],captured[i]);
    $display("FV_BOOT_WORDS 4096");
    $finish;
  end
  initial begin
    #800000000;
    $fatal(1,"boot watchdog timeout");
  end
endmodule
