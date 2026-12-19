`timescale 1ns/1ps
// H2T-2 PMP checker (spec h2t_arch §7): 16 entries, G = 0, OFF/TOR/NA4/NAPOT, L lock.
// Selects the lowest-numbered matching entry; M-mode passes unless that entry has L = 1 and lacks the permission;
// U-mode needs the permission. No matching entry: M-mode passes, U-mode fails. Purely combinational.
// Matching is on the word address. Every access the core issues is naturally aligned and at most 4 bytes (misaligned
// ones fault before PMP is consulted), and with G = 0 every region bound is a multiple of 4 bytes, so an access lies in
// one word and "matches any byte" equals "matches all bytes" (privileged spec §3.7.1). One instance serves fetch
// (ST_FETCH) and data (ST_MEM_CHECK), which never occur in the same cycle.
module h2t_pmp (
    input  logic [16*8-1:0]  cfg,       // pmpcfg bytes, entry i at [8*i +: 8]: R0 W1 X2 A4:3 L7
    input  logic [16*32-1:0] addr,      // pmpaddr registers (address[33:2]), entry i at [32*i +: 32]
    input  logic [31:2]      a,         // word address of the access
    input  logic             m_mode,    // effective privilege is M
    input  logic [2:0]       perm,      // one-hot: R[0] W[1] X[2]
    output logic             ok
);
    wire [32:0] w = {3'b0, a};
    logic [15:0] hit;
    always_comb begin
        for (int i = 0; i < 16; i++) begin
            logic [32:0] y, m, lo;
            y = {1'b0, addr[32*i +: 32]};
            lo = (i == 0) ? 33'd0 : {1'b0, addr[32*(i-1) +: 32]};
            m = y ^ (y + 33'd1);                                       // NAPOT: low t+1 ones = region size in words - 1
            case (cfg[8*i+3 +: 2])
                2'd1: hit[i] = w >= lo && w < y;                       // TOR [pmpaddr[i-1], pmpaddr[i])
                2'd2: hit[i] = w == y;                                 // NA4
                2'd3: hit[i] = (w & ~m) == (y & ~m);                   // NAPOT, >= 8 bytes
                default: hit[i] = 0;                                   // OFF
            endcase
        end
    end
    // Parallel permission terms. A lower matching entry blocks this
    // entry even when the lower entry denies access.
    wire [16:0] prior = {hit,1'b0};
    wire [15:0] grant;
    for (genvar i=0; i<16; i++) begin
        wire allowed = (m_mode && !cfg[8*i+7]) || |(perm & cfg[8*i +: 3]);
        assign grant[i] = hit[i] && allowed && !(|prior[i:0]);
    end
    assign ok = (|grant) || (m_mode && !(|hit));
endmodule
