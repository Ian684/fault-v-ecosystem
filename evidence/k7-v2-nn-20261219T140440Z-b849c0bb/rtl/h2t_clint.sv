`timescale 1ns/1ps
module h2t_clint(
    input logic clk,rst,fire,wr,
    input logic [15:0] off,
    input logic [31:0] data,
    output logic [31:0] rdata,
    output logic [63:0] mtime,
    output logic msip,mtip
);
    logic [63:0] mtimecmp;
    assign mtip = mtime >= mtimecmp;
    always_ff @(posedge clk) begin
        if (rst) begin
            mtime<=0; mtimecmp<=0; msip<=0; rdata<=0;
        end else begin
            if (!(fire && wr && (off==16'hbff8 || off==16'hbffc))) mtime<=mtime+1;
            if (fire) case (off)
                0: begin rdata<={31'b0,msip}; if (wr) msip<=data[0]; end
                16'h4000: begin rdata<=mtimecmp[31:0]; if (wr) mtimecmp[31:0]<=data; end
                16'h4004: begin rdata<=mtimecmp[63:32]; if (wr) mtimecmp[63:32]<=data; end
                16'hbff8: begin rdata<=mtime[31:0]; if (wr) mtime[31:0]<=data; end
                16'hbffc: begin rdata<=mtime[63:32]; if (wr) mtime[63:32]<=data; end
                default: rdata<=0;
            endcase
        end
    end
endmodule
