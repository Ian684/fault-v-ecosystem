`timescale 1ns/1ps
// Fault-V 2.0 G4 descriptor engine with fused output stage (ADR-0019). P = 1: candidate D1; P = 4: candidate D2.
//
// A descriptor computes M outputs, output c (0 <= c < M):
//   acc[c] = bias_c + sum_{i<G} dot4( W(c, i), X(c, i) )
//     bias_c = bias (scalar mode) or BIAS[bias_base + c] (table mode, read on the A port, one cycle per channel group)
//     P = 1: W(c,i) = A[a_base + c*a_stride + i],                         X(c,i) = B[b_base + c*b_stride + i]
//     P = 4: W(c,i) = A[a_base + (c/4)*a_stride + 4*i + (c%4)] (lane-interleaved weights: the 4 lane reads of one
//            cycle hit 4 different banks addr%4), X(c,i) = B[b_base + (c/4)*b_stride + i] (one input word broadcast)
//   Ring mode for B (G5, ADR-0020): if b_wrap != 0, B is a ring occupying [b_lim - b_wrap, b_lim); a B address that
//     reaches b_lim wraps to the ring start. Requires b_stride = 0, G <= b_wrap, b_base inside the ring (else RANGE).
//   rq = 0: raw int32 acc[c] written to dst_base + c.
//   rq = 1: y = rqnt8(acc, rq_m, rq_sh) (exact acc*M, round half away from zero, clamp int8), ReLU if relu = 1;
//           four consecutive outputs packed little-endian into one word written to dst_base + c/4 (unused bytes 0).
// Validation (no memory access on error, done next cycle with error = 1):
//   cause 1 LENGTH  G or M outside 1..1024
//   cause 2 RANGE   any A, B, bias-table or dst word outside [0, MEM_WORDS) (widened arithmetic)
//   cause 3 OVERLAP dst footprint intersects the A, B or bias-table footprint
//   cause 4 ALIGN   P = 4 only: a_base, a_stride or (table mode) bias_base not a multiple of 4
// Abort: as fv2_dot_engine (stop issue, drop queued and future results, drain every pipeline stage, done + aborted).
module fv2_dot_engine2 #(
    parameter int AW = 12,
    parameter int MEM_WORDS = 1 << AW,
    parameter int P = 1,
    parameter int QD = 8
) (
    input  logic            clk, rst,
    input  logic            start, abort,
    input  logic [AW-1:0]   a_base, b_base, dst_base, a_stride, b_stride, bias_base,
    input  logic [AW:0]     b_lim, b_wrap,          // B ring end (exclusive) and size in words; b_wrap = 0: linear
    input  logic [10:0]     groups, outputs,
    input  logic [31:0]     bias,
    input  logic            bias_tbl, rq, relu,
    input  logic [15:0]     rq_m,
    input  logic [4:0]      rq_sh,
    output logic            busy, done, accept, error, aborted,
    output logic [2:0]      cause,
    output logic [P-1:0]    ra_en,
    output logic [P*AW-1:0] ra_addr,
    input  logic [P*32-1:0] ra_data,
    output logic            rb_en,
    output logic [AW-1:0]   rb_addr,
    input  logic [31:0]     rb_data,
    output logic            w_valid,
    input  logic            w_ready,
    output logic [AW-1:0]   w_addr,
    output logic [31:0]     w_data,
    output logic [31:0]     cnt_busy, cnt_issue, cnt_bias, cnt_stall_wq,
    output logic [3:0]      dbg_q_count, dbg_inflight
);
    localparam int WW = AW + 13;
    localparam int QIW = $clog2(QD);          // queue index width
    logic [AW-1:0] v_a_base, v_b_base, v_dst_base, v_a_stride, v_b_stride, v_bias_base;
    logic [AW-1:0] j_a_base, j_b_base, j_dst_base, j_a_stride, j_b_stride, j_bias_base;
    logic [AW-1:0] u_a_base, u_b_base, u_dst_base, u_a_stride, u_b_stride, u_bias_base;
    logic [AW:0] u_b_lim, u_b_wrap;
    logic [10:0] u_groups, u_outputs;
    logic [31:0] u_bias;
    logic u_bias_tbl, u_rq, u_relu;
    logic [15:0] u_rq_m;
    logic [4:0] u_rq_sh;
    logic [AW+10:0] a_span_q, b_span_q;
    logic [AW:0] v_b_lim, v_b_wrap, j_b_lim, j_b_wrap;
    logic [10:0] v_groups, v_outputs, j_groups, j_outputs;
    logic [31:0] v_bias, j_bias;
    logic v_bias_tbl, v_rq, v_relu, j_bias_tbl, j_rq, j_relu;
    logic [15:0] v_rq_m, j_rq_m;
    logic [4:0] v_rq_sh, j_rq_sh;
    // ---------------- validation ----------------
    wire [10:0] ng   = (P == 4) ? ((v_outputs + 11'd3) >> 2) : v_outputs;          // channel groups
    wire [AW+10:0] a_span = (ng - 11'd1) * v_a_stride;
    wire [AW+10:0] b_span = (ng - 11'd1) * v_b_stride;
    // stage 2 of validation works on registered spans and the second descriptor copy u_*
    wire [WW-1:0] a_end = WW'(u_a_base) + WW'(a_span_q) + ((P == 4) ? (WW'(u_groups) << 2) : WW'(u_groups)) - 1;
    wire [WW-1:0] b_end = WW'(u_b_base) + WW'(b_span_q) + WW'(u_groups) - 1;
    wire [WW-1:0] t_end = WW'(u_bias_base) + WW'(u_outputs) - 1;
    wire [WW-1:0] d_end = WW'(u_dst_base) + (u_rq ? WW'((u_outputs + 11'd3) >> 2) : WW'(u_outputs)) - 1;
    wire bad_len   = u_groups == 0 || u_groups > 11'd1024 || u_outputs == 0 || u_outputs > 11'd1024;
    wire ring = u_b_wrap != 0;
    wire [AW:0] ring_lo = u_b_lim - u_b_wrap;
    wire bad_ring = ring && (u_b_lim > (AW+1)'(MEM_WORDS) || u_b_wrap > u_b_lim || (AW+1)'(u_b_base) < ring_lo ||
                             (AW+1)'(u_b_base) >= u_b_lim || (AW+1)'(u_groups) > u_b_wrap || u_groups > 11'd1024 || u_b_stride != 0);
    wire [WW-1:0] bf_lo = ring ? WW'(ring_lo) : WW'(u_b_base);            // B footprint
    wire [WW-1:0] bf_hi = ring ? WW'(u_b_lim) - 1 : b_end;
    wire bad_range = (!ring && b_end >= WW'(MEM_WORDS)) || bad_ring || a_end >= WW'(MEM_WORDS) || d_end >= WW'(MEM_WORDS) ||
                     (u_bias_tbl && t_end >= WW'(MEM_WORDS));
    wire ov = (WW'(u_dst_base) <= a_end && WW'(u_a_base) <= d_end) || (WW'(u_dst_base) <= bf_hi && bf_lo <= d_end) ||
              (u_bias_tbl && WW'(u_dst_base) <= t_end && WW'(u_bias_base) <= d_end);
    wire bad_align = (P == 4) && (u_a_base[1:0] != 0 || u_a_stride[1:0] != 0 || (u_bias_tbl && u_bias_base[1:0] != 0));
    wire [2:0] chk = bad_len ? 3'd1 : bad_range ? 3'd2 : ov ? 3'd3 : bad_align ? 3'd4 : 3'd0;

    // ---------------- descriptor staging (G5 timing, ADR-0020) ----------------
    // The descriptor is sampled (v_*), validated from the samples, and the check result is registered (chk_q) together
    // with the validated descriptor (j_*); the span multiplies get their own stage (u_*, *_span_q). accept therefore
    // needs start held for 4 cycles; the job always runs exactly
    // the descriptor that was validated, even if the inputs change in between.
    logic st1, st2, st3;                 // start held for 1, 2, 3 cycles
    logic [2:0] chk_q;
    always_ff @(posedge clk) begin
        v_a_base <= a_base; v_b_base <= b_base; v_dst_base <= dst_base; v_a_stride <= a_stride; v_b_stride <= b_stride;
        v_bias_base <= bias_base; v_b_lim <= b_lim; v_b_wrap <= b_wrap; v_groups <= groups; v_outputs <= outputs;
        v_bias_tbl <= bias_tbl; v_rq <= rq; v_bias <= bias; v_relu <= relu; v_rq_m <= rq_m; v_rq_sh <= rq_sh;
        u_a_base <= v_a_base; u_b_base <= v_b_base; u_dst_base <= v_dst_base; u_a_stride <= v_a_stride;
        u_b_stride <= v_b_stride; u_bias_base <= v_bias_base; u_b_lim <= v_b_lim; u_b_wrap <= v_b_wrap;
        u_groups <= v_groups; u_outputs <= v_outputs; u_bias_tbl <= v_bias_tbl; u_rq <= v_rq; u_bias <= v_bias;
        u_relu <= v_relu; u_rq_m <= v_rq_m; u_rq_sh <= v_rq_sh; a_span_q <= a_span; b_span_q <= b_span;
        j_a_base <= u_a_base; j_b_base <= u_b_base; j_dst_base <= u_dst_base; j_a_stride <= u_a_stride;
        j_b_stride <= u_b_stride; j_bias_base <= u_bias_base; j_b_lim <= u_b_lim; j_b_wrap <= u_b_wrap;
        j_groups <= u_groups; j_outputs <= u_outputs; j_bias_tbl <= u_bias_tbl; j_rq <= u_rq; j_bias <= u_bias;
        j_relu <= u_relu; j_rq_m <= u_rq_m; j_rq_sh <= u_rq_sh;
        chk_q <= chk;
        st1 <= start && !rst; st2 <= st1 && start && !rst; st3 <= st2 && start && !rst;
    end

    // ---------------- latched descriptor ----------------
    logic [10:0] g_r, m_r;
    logic [AW-1:0] dst_r, as_r, bs_r, bb_r;
    logic [31:0] bias_r;
    logic tbl_r, rq_r, relu_r;
    logic signed [15:0] rqm_r;
    logic [4:0] rqsh_r;

    // ---------------- issue ----------------
    logic issuing, aborting, err_pend, busy_q, ph_bias;
    logic [10:0] mg, i;
    logic [AW-1:0] a_row, b_row;
    logic [AW:0] blim_r, bwrap_r;
    logic [3:0] q_count, inflight;
    wire [4:0] pushw = rq_r ? 5'd1 : 5'(P);
    // stall unless the queue can hold the pushes of every in-flight group plus the one being issued
    wire q_full_soon = (6'(q_count) + 6'(inflight) * 6'(pushw)) > 6'(QD) - 6'(pushw);
    wire step = issuing && !q_full_soon;                // one issue slot (bias or data)
    wire is_bias = tbl_r && ph_bias;
    wire last_i = (i == g_r - 1);
    wire last_grp = (mg + 11'(P) >= m_r);
    logic [P-1:0] act;
    always_comb for (int k = 0; k < P; k++) act[k] = (mg + 11'(k)) < m_r;
    always_comb for (int k = 0; k < P; k++) begin
        ra_en[k] = step && act[k];
        if (is_bias) ra_addr[k*AW +: AW] = bb_r + AW'(mg) + AW'(k);
        else if (P == 4) ra_addr[k*AW +: AW] = a_row + (AW'(i) << 2) + AW'(k);
        else ra_addr[k*AW +: AW] = a_row + AW'(i);
    end
    assign rb_en = step && !is_bias;
    wire [AW:0] b_sum = (AW+1)'(b_row) + (AW+1)'(i);
    assign rb_addr = (bwrap_r != 0 && b_sum >= blim_r) ? AW'(b_sum - bwrap_r) : AW'(b_sum);
    wire do_abort = abort && busy && !aborting;
    wire data_last = step && !is_bias && last_i;         // last data cycle of a channel group

    // ---------------- datapath pipeline: v1 data valid, v2 products, v3 sums ----------------
    logic v1, v2, v3, b1, b2, b3, l1, l2, l3, e1, e2, e3;        // valid, bias cycle, last group cycle, last of job
    logic [P-1:0] a1, a2, a3;
    logic [10:0] mg1, mg2, mg3;
    logic signed [15:0] p2 [P][4];
    logic signed [31:0] bq2 [P];
    logic signed [31:0] s3 [P];
    logic signed [31:0] acc [P];
    logic signed [31:0] res [P];
    wire fin = v3 && l3 && !b3;
    always_comb for (int k = 0; k < P; k++) res[k] = acc[k] + s3[k];

    // ---------------- requant pipeline (rq = 1): R1 product, R2 magnitude, R3 round/shift, R4 sign/clamp/ReLU ----
    logic r1, r2, r3, r4, re1, re2, re3, re4;
    logic [P-1:0] ra1, ra2, ra3, ra4;
    logic [10:0] rm1, rm2, rm3, rm4;
    logic signed [47:0] prod1 [P];
    logic [47:0] mag2 [P], rmag3 [P];
    logic neg2 [P], neg3 [P];
    logic [7:0] y4 [P];
    wire [47:0] rbias = (rqsh_r == 0) ? 48'd0 : (48'd1 << (rqsh_r - 5'd1));
    function automatic logic [7:0] clamp_relu(input logic [47:0] m, input logic n, input logic rl);
        logic signed [48:0] v;
        logic [7:0] y;
        v = n ? -$signed({1'b0, m}) : $signed({1'b0, m});
        if (v > 49'sd127) y = 8'd127;
        else if (v < -49'sd128) begin if (rl) y = 8'd0; else y = 8'h80; end
        else if (rl && v < 0) y = 8'd0;
        else y = v[7:0];
        clamp_relu = y;                   // single exit (yosys-compatible)
    endfunction

    // ---------------- write queue ----------------
    logic [31:0] q_data [QD];
    logic [AW-1:0] q_addr [QD];
    logic [$clog2(QD)-1:0] q_head, q_tail;
    logic [31:0] pk;                                       // P = 1 packing register
    logic [P-1:0] pushv; logic [31:0] pushd [P]; logic [AW-1:0] pusha [P];
    logic [3:0] npush;
    wire exit_grp = rq_r ? r4 : fin;                       // a channel group leaves the pipeline
    always_comb begin
        npush = 0; pushv = '0;
        for (int k = 0; k < P; k++) begin pushd[k] = 0; pusha[k] = 0; end
        if (!rq_r && fin) begin
            for (int k = 0; k < P; k++) begin
                pushv[k] = a3[k]; pushd[k] = res[k]; pusha[k] = dst_r + AW'(mg3) + AW'(k);
            end
        end else if (rq_r && r4) begin
            if (P == 4) begin
                pushv[0] = 1'b1; pusha[0] = dst_r + AW'(rm4 >> 2);
                for (int k = 0; k < P; k++) pushd[0][k*8 +: 8] = ra4[k] ? y4[k] : 8'd0;
            end else if (rm4[1:0] == 2'd3 || re4) begin
                pushv[0] = 1'b1; pusha[0] = dst_r + AW'(rm4 >> 2);
                pushd[0] = pk; pushd[0][rm4[1:0]*8 +: 8] = y4[0];
            end
        end
        for (int k = 0; k < P; k++) npush += pushv[k];
    end
    assign w_valid = q_count != 0 && !aborting;
    assign w_addr = q_addr[q_head];
    assign w_data = q_data[q_head];
    wire pop = w_valid && w_ready;
    assign accept = start && st1 && st2 && st3 && !busy && !busy_q && !err_pend && !done;   // start held >= 4 cycles
    assign busy = issuing || aborting || v1 || v2 || v3 || r1 || r2 || r3 || r4 || q_count != 0 || inflight != 0;
    assign dbg_q_count = q_count;
    assign dbg_inflight = inflight;

    always_ff @(posedge clk) begin
        if (rst) begin
            issuing <= 0; aborting <= 0; err_pend <= 0; busy_q <= 0; done <= 0; error <= 0; aborted <= 0; cause <= 0;
            ph_bias <= 0; mg <= 0; i <= 0; a_row <= 0; b_row <= 0; blim_r <= 0; bwrap_r <= 0; q_count <= 0; inflight <= 0; q_head <= 0; q_tail <= 0;
            v1 <= 0; v2 <= 0; v3 <= 0; r1 <= 0; r2 <= 0; r3 <= 0; r4 <= 0; pk <= 0;
            cnt_busy <= 0; cnt_issue <= 0; cnt_bias <= 0; cnt_stall_wq <= 0;
            g_r <= 1; m_r <= 1; dst_r <= 0; as_r <= 0; bs_r <= 0; bb_r <= 0; bias_r <= 0; tbl_r <= 0; rq_r <= 0;
            relu_r <= 0; rqm_r <= 0; rqsh_r <= 0;
            for (int k = 0; k < P; k++) acc[k] <= 0;
        end else begin
            done <= 0;
            if (accept) begin
                error <= chk_q != 0; cause <= chk_q; aborted <= 0;
                cnt_busy <= 0; cnt_issue <= 0; cnt_bias <= 0; cnt_stall_wq <= 0;
                if (chk_q != 0) err_pend <= 1;
                else begin
                    issuing <= 1; mg <= 0; i <= 0; a_row <= j_a_base; b_row <= j_b_base; ph_bias <= j_bias_tbl; pk <= 0;
                    blim_r <= j_b_lim; bwrap_r <= j_b_wrap;
                    g_r <= j_groups; m_r <= j_outputs; dst_r <= j_dst_base; as_r <= j_a_stride; bs_r <= j_b_stride;
                    bb_r <= j_bias_base; bias_r <= j_bias_tbl ? 32'd0 : j_bias; tbl_r <= j_bias_tbl; rq_r <= j_rq; relu_r <= j_relu;
                    rqm_r <= $signed(j_rq_m); rqsh_r <= j_rq_sh;
                    for (int k = 0; k < P; k++) acc[k] <= j_bias_tbl ? 32'sd0 : $signed(j_bias);
                end
            end
            if (err_pend) begin err_pend <= 0; done <= 1; end
            if (do_abort) begin issuing <= 0; aborting <= 1; aborted <= 1; end
            if (busy) cnt_busy <= cnt_busy + 1;
            if (issuing && q_full_soon) cnt_stall_wq <= cnt_stall_wq + 1;
            // issue
            if (step && !do_abort) begin
                if (is_bias) begin ph_bias <= 0; cnt_bias <= cnt_bias + 1; end
                else begin
                    cnt_issue <= cnt_issue + 1;
                    if (last_i) begin
                        i <= 0; mg <= mg + 11'(P); a_row <= a_row + as_r; b_row <= b_row + bs_r; ph_bias <= tbl_r;
                        if (last_grp) issuing <= 0;
                    end else i <= i + 1;
                end
            end
            v1 <= step && !do_abort; b1 <= is_bias; l1 <= last_i; e1 <= last_grp; a1 <= act; mg1 <= mg;
            v2 <= v1 && !aborting; b2 <= b1; l2 <= l1; e2 <= e1; a2 <= a1; mg2 <= mg1;
            for (int k = 0; k < P; k++) begin
                bq2[k] <= $signed(ra_data[k*32 +: 32]);
                for (int j = 0; j < 4; j++)
                    p2[k][j] <= $signed(ra_data[k*32 + j*8 +: 8]) * $signed({1'b0, rb_data[j*8 +: 8]});
            end
            v3 <= v2 && !aborting; b3 <= b2; l3 <= l2; e3 <= e2; a3 <= a2; mg3 <= mg2;
            for (int k = 0; k < P; k++)
                s3[k] <= b2 ? bq2[k] : 32'(18'(p2[k][0]) + 18'(p2[k][1]) + 18'(p2[k][2]) + 18'(p2[k][3]));
            if (v3) for (int k = 0; k < P; k++) acc[k] <= fin ? $signed(bias_r) : acc[k] + s3[k];
            // requant pipeline
            r1 <= rq_r && fin && !aborting; re1 <= e3; ra1 <= a3; rm1 <= mg3;
            for (int k = 0; k < P; k++) prod1[k] <= res[k] * rqm_r;
            r2 <= r1 && !aborting; re2 <= re1; ra2 <= ra1; rm2 <= rm1;
            for (int k = 0; k < P; k++) begin
                neg2[k] <= prod1[k][47]; mag2[k] <= prod1[k][47] ? 48'(-prod1[k]) : 48'(prod1[k]);
            end
            r3 <= r2 && !aborting; re3 <= re2; ra3 <= ra2; rm3 <= rm2;
            for (int k = 0; k < P; k++) begin neg3[k] <= neg2[k]; rmag3[k] <= (mag2[k] + rbias) >> rqsh_r; end
            r4 <= r3 && !aborting; re4 <= re3; ra4 <= ra3; rm4 <= rm3;
            for (int k = 0; k < P; k++) y4[k] <= clamp_relu(rmag3[k], neg3[k], relu_r);
            if (P == 1 && rq_r && r4) begin
                if (rm4[1:0] == 2'd3 || re4) pk <= 0;
                else pk[rm4[1:0]*8 +: 8] <= y4[0];
            end
            // queue
            if (do_abort || aborting) begin
                q_count <= 0; q_head <= q_tail; inflight <= 0; pk <= 0;
            end else begin
                for (int k = 0; k < P; k++)      // active lanes are always a prefix, so slot = tail + lane
                    if (pushv[k]) begin q_data[QIW'(q_tail + k)] <= pushd[k]; q_addr[QIW'(q_tail + k)] <= pusha[k]; end  // index wraps mod QD
                q_tail <= q_tail + npush;
                q_count <= q_count + npush - pop;
                if (pop) q_head <= q_head + 1;
                inflight <= inflight + (data_last && !do_abort) - exit_grp;
            end
            if (aborting && !v1 && !v2 && !v3 && !r1 && !r2 && !r3 && !r4) aborting <= 0;
            busy_q <= busy;
            if (busy_q && !busy) done <= 1;
        end
    end
endmodule
