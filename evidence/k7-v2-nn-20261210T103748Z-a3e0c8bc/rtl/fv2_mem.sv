`timescale 1ns/1ps
// Fault-V 2.0 G7 data-memory region (ADR-0022): a drop-in replacement of fault_v_memory for DMEM / scratchpad that
// keeps its legacy request/response behaviour and its hierarchy (banks[k].u_sram, so the frozen 1.0 testbenches that
// peek at memory run unchanged), plus an engine port on the same sky130_sram_2kbyte_1rw1r_32x512_8 macros:
//   engine A read on port 0, B read on port 1 (port 1 was unused in 1.0), W write on port 0 when A does not use the
//   same bank in that cycle; read data one cycle after the request (macro captures at the rising edge).
// The legacy port is not accepted while `eng_owns` (the streaming sequencer is busy); the CPU waits.
// Engine addresses are region-local word indices; fv2_soc routes engine words 0..4095 to DMEM, 4096..5119 to scratch.
module fv2_mem_region #(
    parameter logic [31:0] BASE_ADDR = 32'h10000000,
    parameter integer WORDS = 4096,
    parameter bit WITH_STATUS = 0,
    parameter integer RESPONSE_DELAY = 1
) (
    input  logic clk, rst, req_valid, req_write,
    output logic req_ready,
    input  logic [31:0] req_addr, req_wdata,
    input  logic [3:0] req_wstrb,
    output logic rsp_valid,
    input  logic rsp_ready,
    output logic [31:0] rsp_data,
    output logic rsp_err,
    output logic [31:0] program_status,
    input  logic boot_valid,
    input  logic [31:0] boot_addr, boot_wdata,
    input  logic [3:0] boot_wstrb,
    output logic boot_ready,
    // engine (region-local word addresses)
    input  logic eng_owns,
    input  logic ra_en, rb_en, w_en,
    input  logic [12:0] ra_addr, rb_addr, w_addr,
    input  logic [31:0] w_data,
    output logic [31:0] ra_data, rb_data
);
    localparam integer BANKS = WORDS / 512;
    localparam integer BB = (BANKS > 1) ? $clog2(BANKS) : 1;
    logic busy, read_pending;
    integer remaining;
    logic [BB-1:0] read_bank;
    wire [31:0] word_index = (req_addr - BASE_ADDR) >> 2;
    wire [31:0] boot_index = (boot_addr - BASE_ADDR) >> 2;
    wire ram_hit = req_addr >= BASE_ADDR && word_index < WORDS && req_addr[1:0] == 0;
    wire boot_hit = boot_addr >= BASE_ADDR && boot_index < WORDS && boot_addr[1:0] == 0;
    wire status_hit = WITH_STATUS && req_addr == 32'h20000000;
    wire request_fire = req_valid && req_ready;
    wire ram_fire = request_fire && ram_hit;
    wire boot_fire = boot_valid && boot_ready;
    wire [BANKS-1:0][31:0] bank_data, bank_data1;
    assign boot_ready = !busy && !rsp_valid && boot_hit && !eng_owns;
    assign req_ready = !rst && !busy && !rsp_valid && !boot_valid && !eng_owns;
    wire [3:0] ra_b = ra_addr[12:9], rb_b = rb_addr[12:9], w_b = w_addr[12:9];
    for (genvar k = 0; k < BANKS; k++) begin : banks
        wire leg_sel = boot_fire ? (boot_index >> 9) == k : ram_fire && (word_index >> 9) == k;
        wire e_rd = eng_owns && ra_en && ra_b == k;
        wire e_wr = eng_owns && w_en && w_b == k;
        wire [8:0] address = e_rd ? ra_addr[8:0] : e_wr ? w_addr[8:0] : boot_fire ? boot_index[8:0] : word_index[8:0];
        wire cs0 = e_rd || e_wr || leg_sel;
        wire we0 = e_rd ? 1'b0 : e_wr ? 1'b1 : (boot_fire || req_write);
        sky130_sram_2kbyte_1rw1r_32x512_8 u_sram(
            .clk0(clk), .csb0(!cs0), .web0(!we0),
            .wmask0(e_wr ? 4'hf : boot_fire ? boot_wstrb : req_wstrb), .addr0(address),
            .din0(e_wr ? w_data : boot_fire ? boot_wdata : req_wdata), .dout0(bank_data[k]),
            .clk1(clk), .csb1(!(eng_owns && rb_en && rb_b == k)), .addr1(rb_addr[8:0]), .dout1(bank_data1[k]));
    end
    logic [3:0] ra_bq, rb_bq;
    always_ff @(posedge clk) begin ra_bq <= ra_b; rb_bq <= rb_b; end
    assign ra_data = bank_data[ra_bq[BB-1:0]];
    assign rb_data = bank_data1[rb_bq[BB-1:0]];
    always_ff @(posedge clk) begin
        if (rst) begin
            busy <= 0; remaining <= 0; read_pending <= 0; read_bank <= 0;
            rsp_valid <= 0; rsp_err <= 0; rsp_data <= 0; program_status <= 0;
        end else begin
            if (rsp_valid && rsp_ready) rsp_valid <= 0;
            if (read_pending) begin rsp_data <= bank_data[read_bank]; read_pending <= 0; end
            if (request_fire) begin
                busy <= 1; remaining <= (RESPONSE_DELAY < 1) ? 1 : RESPONSE_DELAY;
                rsp_data <= 0; rsp_err <= 0;
                if (ram_hit) begin
                    if (!req_write) begin read_pending <= 1; read_bank <= word_index[9 +: BB]; end
                end else if (status_hit) begin
                    if (req_write && req_wstrb != 4'hf) rsp_err <= 1;
                    else begin rsp_data <= program_status; if (req_write) program_status <= req_wdata; end
                end else rsp_err <= 1;
            end
            if (busy) begin
                if (remaining <= 1) begin busy <= 0; rsp_valid <= 1; end
                else remaining <= remaining - 1;
            end
        end
    end
endmodule
