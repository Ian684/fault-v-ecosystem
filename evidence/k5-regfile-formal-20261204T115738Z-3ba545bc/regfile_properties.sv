module regfile_properties #(parameter [4:0] WATCHED = 7, parameter SWAP = 0)(
    input wire clk, rst, rd_we,
    input wire [4:0] rd_addr,
    input wire [31:0] rd_data,
    output wire ok, nonzero_read,
    output wire [31:0] rs1_data, rs2_data
);
    wire [4:0] rs1_addr = SWAP ? WATCHED : 0;
    wire [4:0] rs2_addr = SWAP ? 0 : WATCHED;
    reg [31:0] shadow;
    regfile dut(.clk(clk), .rst(rst), .rd_we(rd_we), .rd_addr(rd_addr), .rd_data(rd_data),
                .rs1_addr(rs1_addr), .rs2_addr(rs2_addr), .rs1_data(rs1_data), .rs2_data(rs2_data));
    always @(posedge clk) begin
        if (rst) shadow <= 0;
        else if (rd_we && rd_addr == WATCHED) shadow <= rd_data;
    end
    assign ok = ((rs1_addr != 0 || rs1_data == 0) && (rs2_addr != 0 || rs2_data == 0) &&
                 (rs1_addr != WATCHED || rs1_data == shadow) && (rs2_addr != WATCHED || rs2_data == shadow));
    assign nonzero_read = SWAP ? rs1_data != 0 : rs2_data != 0;
endmodule
