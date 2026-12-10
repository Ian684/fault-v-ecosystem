`timescale 1ns/1ps
// G5 (ADR-0020): ring index arithmetic of fv2_seq, isolated so that it can be proven (verify/formal/ring_chk).
// All indices are W-bit modular. Inputs describe one window read [a, a+k-1] from an input ring (hi_i, cap_i, slot_hi_i
// = slot of hi_i) and one frame write n into an output ring (rd_o = lowest unreleased index, cap_o, slot_hi_o = slot of
// frame n-1). Outputs:
//   stale    window not resident: last frame not produced yet (hi_i - last < 0) or first frame overwritten
//            (hi_i - a >= cap_i)
//   over     writing frame n would overwrite an unreleased frame (n - rd_o >= cap_o)
//   slot_a   slot of index a (valid when !stale), slot_n = slot of n (= next slot after slot_hi_o)
//   misalign the byte offset of slot_a or slot_n is not a multiple of 4
// Lemma W (spec/theorem_R.md, proven for W = 6 by verify/formal/ring_chk): if the true distances |hi_i - a|,
// |hi_i - (a+k-1)| and |n - rd_o| are below 2^(W-2) and k, cap < 2^(W-2), these outputs equal the outputs of the same
// definitions evaluated on unbounded integers.
module fv2_ring_chk #(parameter int W = 16) (
    input  logic [W-1:0] hi_i, a, n, rd_o,
    input  logic [W-2:0] cap_i, slot_hi_i, cap_o, slot_hi_o,
    input  logic [15:0]  k,
    input  logic [7:0]   fb_i, fb_o,
    output logic         stale, over, misalign,
    output logic [W-2:0] slot_a, slot_n,
    output logic [31:0]  boff, doff
);
    wire [W-1:0] last = a + W'(k) - W'(1);
    wire [W-1:0] dhi  = hi_i - last;
    wire [W-1:0] dlo  = hi_i - a;
    wire [W-1:0] dov  = n - rd_o;
    assign stale = dhi[W-1] || ({1'b0, dlo} >= {2'b00, cap_i});
    assign over  = !dov[W-1] && ({1'b0, dov} >= {2'b00, cap_o});
    // slot of a = slot_hi_i - dlo (mod cap_i), with 0 <= dlo < cap_i when !stale
    wire [W:0] sb = {2'b00, slot_hi_i} - {1'b0, dlo};
    assign slot_a = sb[W] ? (W-1)'(sb + {2'b00, cap_i} - 1'b1) : (W-1)'(sb);
    assign slot_n = ({1'b0, slot_hi_o} + 1'b1 == {1'b0, cap_o}) ? '0 : slot_hi_o + 1'b1;
    assign boff = 32'(slot_a) * 32'(fb_i);
    assign doff = 32'(slot_n) * 32'(fb_o);
    assign misalign = boff[1:0] != 2'd0 || doff[1:0] != 2'd0;
endmodule
