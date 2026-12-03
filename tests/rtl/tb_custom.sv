`timescale 1ns/1ps

module tb_custom;
  import fault_v_pkg::*;
  logic clk=0, rst=1, request=0, ready, valid, response=0;
  always #5 clk=~clk;
  logic [31:0] a, b, acc, data, expected;
  custom_op_t op;
  integer file_handle, code, count, fields;
  custom_exec dut(.clk(clk),.rst(rst),.req_valid(request),.req_ready(ready),
                  .req_op(op),.req_a(a),.req_b(b),.req_acc(acc),
                  .rsp_valid(valid),.rsp_ready(response),.rsp_result(data));
  initial begin
    file_handle=$fopen("vectors.txt","r");
    if (!file_handle) $fatal(1,"missing vectors");
    count=0;
    repeat(3) @(negedge clk);
    rst=0;
    #1;
    while (!$feof(file_handle)) begin
      fields=$fscanf(file_handle,"%d %h %h %h %h",code,a,b,acc,expected);
      if (fields==-1 && $feof(file_handle)) break;
      if (fields!=5 || code<0 || code>11) $fatal(1,"malformed vector %0d",count);
      if (!ready) $fatal(1,"missing ready for vector %0d",count);
      op=custom_op_t'(code);
      request=1;
      @(negedge clk);
      request=0;
      repeat(8) begin
        if(valid) break;
        @(negedge clk);
      end
      if (!valid || data !== expected)
        $fatal(1,"vector=%0d op=%0d a=%h b=%h acc=%h expected=%h observed=%h",
                 count,code,a,b,acc,expected,data);
      response=1;
      @(negedge clk);
      response=0;
      count++;
    end
    $display("FV_CUSTOM_MATCHED %0d",count);
    $finish;
  end
endmodule
