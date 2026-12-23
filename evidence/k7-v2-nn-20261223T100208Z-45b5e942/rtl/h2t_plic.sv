`timescale 1ns/1ps
// H2T-3 PLIC (h2t_arch §6.2): 8 level-triggered sources, one context (hart 0 M-mode), standard offsets
// (priority 0x000000 + 4*id, pending 0x001000, enable 0x002000, threshold 0x200000, claim/complete 0x200004).
// Gateway: pending = level & ~claimed. A claim read returns the highest-priority pending enabled source with
// priority > threshold (ties to the lowest id), 0 if none, and marks it claimed; a write of id completes it.
// The claim read is the only access with a side effect. Word accesses only (checked by the CPU, §2).
module h2t_plic(
    input logic clk,rst,fire,wr,
    input logic [21:0] off,
    input logic [31:0] data,
    input logic [8:1] src,
    output logic [31:0] rdata,
    output logic meip
);
    logic [2:0] prio [1:8];
    logic [2:0] thr;
    logic [8:1] en, claimed;
    wire [8:1] pending = src & ~claimed;
    logic [8:1] eligible;
    logic [3:0] best;
    always_comb begin
        logic [2:0] bp;
        best = 0; bp = 0;
        for (int i = 1; i <= 8; i++) begin
            eligible[i] = pending[i] && en[i] && prio[i] > thr;
            if (eligible[i] && (best == 0 || prio[i] > bp)) begin best = 4'(i); bp = prio[i]; end
        end
    end
    // Notification lags live claim arbitration by one clock (§6.2).
    always_ff @(posedge clk) meip <= rst ? 1'b0 : |eligible;
    always_ff @(posedge clk) begin
        if (rst) begin
            for (int i = 1; i <= 8; i++) prio[i] <= 0;
            thr <= 0; en <= 0; claimed <= 0; rdata <= 0;
        end else if (fire) begin
            rdata <= 0;
            if (off[21:6] == 0 && off[5:2] <= 8) begin                 // priority[id], id 0 reserved
                if (off[5:2] != 0) begin
                    rdata <= {29'b0, prio[off[5:2]]};
                    if (wr) prio[off[5:2]] <= data[2:0];
                end
            end else case (off)
                22'h001000: rdata <= {23'b0, pending, 1'b0};
                22'h002000: begin rdata <= {23'b0, en, 1'b0}; if (wr) en <= data[8:1]; end
                22'h200000: begin rdata <= {29'b0, thr}; if (wr) thr <= data[2:0]; end
                22'h200004: if (wr) begin
                                if (data >= 1 && data <= 8) claimed[data[3:0]] <= 1'b0;
                            end else begin
                                rdata <= {28'b0, best};
                                if (best != 0) claimed[best] <= 1'b1;
                            end
                default: ;
            endcase
        end
    end
endmodule
