`timescale 1ns/1ps
// G5 (E25, E15 tag wrap): Lemma W for fv2_ring_chk. True indices T_* live in a wide non-negative domain (X bits); the
// RTL only sees their low W bits. Under the bounds below, every output equals the definition on true integers.
//   bounds: 1 <= cap < 2^(W-2), 1 <= k < 2^(W-2), |T_hi - T_a| < 2^(W-2), |T_n - T_rd| < 2^(W-2),
//           slot_hi_i = T_hi mod cap_i, slot_hi_o = (T_n - 1) mod cap_o.
module ring_chk_formal #(parameter int W = 6) ();
    localparam int X = W + 6;
    localparam int B = 1 << (W - 2);
    (* anyconst *) logic [X-1:0] T_hi, T_a, T_n, T_rd;
    (* anyconst *) logic [W-2:0] cap_i, cap_o;
    (* anyconst *) logic [15:0] k;
    (* anyconst *) logic [7:0] fb_i, fb_o;
    wire [W-2:0] slot_hi_i = (W-1)'(T_hi % X'(cap_i));
    wire [W-2:0] slot_hi_o = (W-1)'((T_n - 1) % X'(cap_o));
    wire stale, over, misalign; wire [W-2:0] slot_a, slot_n; wire [31:0] boff, doff;
    fv2_ring_chk #(.W(W)) dut(.hi_i(T_hi[W-1:0]), .a(T_a[W-1:0]), .n(T_n[W-1:0]), .rd_o(T_rd[W-1:0]), .cap_i, .cap_o,
        .slot_hi_i, .slot_hi_o, .k, .fb_i, .fb_o, .stale, .over, .misalign, .slot_a, .slot_n, .boff, .doff);
    // true-integer definitions
    wire [X-1:0] T_last = T_a + X'(k) - 1;
    wire t_stale = (T_hi < T_last) || (T_hi - T_a >= X'(cap_i));
    wire t_over  = (T_n >= T_rd + X'(cap_o));
    wire [X-1:0] t_sa = T_a % X'(cap_i);
    wire [X-1:0] t_sn = T_n % X'(cap_o);
    wire t_mis = ((t_sa * X'(fb_i)) % 4 != 0) || ((t_sn * X'(fb_o)) % 4 != 0);
    wire [X-1:0] d_ha = (T_hi >= T_a) ? T_hi - T_a : T_a - T_hi;
    wire [X-1:0] d_nr = (T_n >= T_rd) ? T_n - T_rd : T_rd - T_n;
    always_comb begin
        assume (cap_i >= 1 && cap_i < B && cap_o >= 1 && cap_o < B);
        assume (k >= 1 && k < B);
        assume (T_hi >= X'(1 << (X - 3)) && T_hi < X'(1 << (X - 2)));      // keep the wide arithmetic away from wrap
        assume (d_ha < B && d_nr < B);
        assume (T_n >= X'(1 << (X - 3)) && T_n < X'(1 << (X - 2)));
        assert (stale == t_stale);
        assert (over == t_over);
        assert (slot_n == (W-1)'(t_sn));
        if (!t_stale) begin
            assert (slot_a == (W-1)'(t_sa));
            assert (misalign == t_mis);
        end
    end
    // LAB06 reachability witness: FAIL = reachable under the harness assumptions
    always_comb assert (!(!t_stale && ({1'b0, slot_hi_i} < {1'b0, (W-1)'(T_hi - T_a)})));
endmodule
