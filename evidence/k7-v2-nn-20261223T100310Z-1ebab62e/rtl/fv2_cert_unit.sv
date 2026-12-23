`timescale 1ns/1ps
// Fault-V 2.0 G6 certified-head bound unit, row-serial (ADR-0021; spec/cert_theorem.md).
//
// Per window: `start` -> UCOMP: U_j = relu(rqnt8(B1_j + sum_{f<T} xmax_f * Pos_jf, M1, sh1)) from the per-frame maxima
// the sequencer recorded (trusted: no software path into U) -> INIT: every accumulator row = base + sum_j box term ->
// SCAN -> ready; then one `step` per hidden unit in index order, accepted when `idle`: UPD (one row per cycle) -> SCAN.
//   SCHEME 0 (pair):  rows p = (k,m), k != m (K(K-1) rows, grouped by k). L_p = (b_k - b_m) + sum_j min(D_pj*lo_j, D_pj*hi_j);
//                     certify k iff every row of group k is > 0.
//   SCHEME 1 (class): rows k (K rows, two accumulators): lo_k (min terms) and hi_k (max terms);
//                     certify k iff lo_k > max_{m != k} hi_m (the scan keeps the two largest hi values).
// lo_j = hi_j = h_j for consumed units, [0, U_j] otherwise: exact box extrema (Lemma 2) + strict inequalities.
// Tables and accumulators are small RAMs touched one row per cycle, so the cost is cycles, not parallel datapaths:
//   UCOMP H*(T+3), INIT R*H, SCAN R (pair) / 2K (class), UPD R per step. The first G6 version updated all rows in
//   parallel (fv2_cert_unit_parallel.sv): 28,229 LUT / 26,333 FF for K = 10 (pair) -- an ADR-0021 data point.
// contract_err (sticky until start): h > U, a step while not idle, or a step beyond H. Certification is monotone
// (the box only shrinks), so `certified` stays set until the next start unless contract_err.
module fv2_cert_unit #(
    parameter int K = 10,
    parameter int H = 16,
    parameter int T = 32,
    parameter int SCHEME = 0,
    parameter int WL = 24,
    parameter int R = (SCHEME == 0) ? K * (K - 1) : K
) (
    input  logic            clk, rst,
    input  logic            tbl_we,
    input  logic [1:0]      tbl_sel,                // 0 coef[row][j] (9b), 1 base[row] (WL), 2 Pos[j][f] (16b), 3 B1[j] (32b)
    input  logic [7:0]      tbl_row,
    input  logic [7:0]      tbl_j,
    input  logic [31:0]     tbl_data,
    input  logic            start,
    input  logic [15:0]     m1,
    input  logic [4:0]      sh1,
    output logic [7:0]      x_f,
    input  logic [7:0]      x_val,
    input  logic            step,
    input  logic [7:0]      step_h,
    output logic            ready,                  // box computed for this window
    output logic            idle,                   // ready and not processing: a step may be issued
    output logic            certified,
    output logic [3:0]      cert_class,
    output logic [7:0]      steps,
    output logic            contract_err,
    output logic [H*8-1:0]  u_dbg
);
    localparam int RW = $clog2(R + 1);
    logic signed [8:0]  coef [R * H];
    logic signed [WL-1:0] base [R];
    logic [15:0] pos [H * T];
    logic signed [31:0] b1 [H];
    always_ff @(posedge clk) if (tbl_we) case (tbl_sel)
        2'd0: coef[tbl_row * H + tbl_j] <= $signed(tbl_data[8:0]);
        2'd1: base[tbl_row] <= $signed(tbl_data[WL-1:0]);
        2'd2: pos[tbl_row * T + tbl_j] <= tbl_data[15:0];
        2'd3: b1[tbl_row] <= $signed(tbl_data);
    endcase
    logic [7:0] U [H];
    always_comb for (int j = 0; j < H; j++) u_dbg[j*8 +: 8] = U[j];
    logic signed [WL-1:0] accA [R], accB [R];       // pair: accA = L; class: accA = lo, accB = hi

    typedef enum logic [3:0] {C_IDLE, C_UMAC, C_URQ1, C_URQ2, C_URQ3, C_INIT, C_SCAN, C_SCAN2, C_READY, C_UPD} cst_t;
    cst_t cs;
    logic [7:0] uj, uf, jj, hs;
    logic [RW-1:0] row;
    logic signed [31:0] uacc;
    logic signed [47:0] uprod;
    logic [47:0] umag;
    logic uneg, boxed;
    logic signed [WL-1:0] sumA, sumB;
    logic [K-1:0] okv; logic grp_ok;
    logic signed [WL-1:0] max1, max2; logic [3:0] amax;
    assign x_f = uf;
    assign ready = boxed;
    assign idle = cs == C_READY;
    wire [47:0] urb = (sh1 == 0) ? 48'd0 : (48'd1 << (sh1 - 5'd1));
    wire [47:0] rm_w = (umag + urb) >> sh1;
    wire [7:0] jsel = (cs == C_INIT) ? jj : steps;
    wire signed [8:0] c_rj = coef[row * H + jsel];
    wire [7:0] Uj = U[jsel];
    wire signed [17:0] t_cu = c_rj * $signed({1'b0, Uj});
    wire signed [17:0] t_ch = c_rj * $signed({1'b0, hs});
    wire signed [WL-1:0] bmin = WL'(t_cu < 0 ? t_cu : 18'sd0);
    wire signed [WL-1:0] bmax = WL'(t_cu > 0 ? t_cu : 18'sd0);
    wire [3:0] row_k = (SCHEME == 0) ? 4'(row / (K - 1)) : 4'(row);
    wire row_last_in_grp = (SCHEME == 0) ? ((row % (K - 1)) == RW'(K - 2)) : 1'b1;
    wire signed [WL-1:0] curA = accA[row], curB = accB[row];
    always_ff @(posedge clk) begin
        if (rst) begin
            cs <= C_IDLE; steps <= 0; contract_err <= 0; certified <= 0; cert_class <= 0; boxed <= 0; row <= 0;
        end else if (start) begin
            cs <= C_UMAC; uj <= 0; uf <= 0; uacc <= b1[0]; steps <= 0; contract_err <= 0; certified <= 0;
            cert_class <= 0; boxed <= 0;
        end else begin
            if (step && cs != C_READY) contract_err <= 1;
            case (cs)
                C_UMAC: begin
                    uacc <= uacc + $signed({1'b0, x_val}) * $signed({1'b0, pos[uj * T + uf]});
                    if (uf == 8'(T - 1)) begin uf <= 0; cs <= C_URQ1; end else uf <= uf + 1;
                end
                C_URQ1: begin uprod <= uacc * $signed(m1); cs <= C_URQ2; end
                C_URQ2: begin uneg <= uprod[47]; umag <= uprod[47] ? 48'(-uprod) : 48'(uprod); cs <= C_URQ3; end
                C_URQ3: begin
                    U[uj] <= (uneg || rm_w == 0) ? 8'd0 : (rm_w > 48'd127 ? 8'd127 : rm_w[7:0]);
                    if (uj == 8'(H - 1)) begin
                        cs <= C_INIT; row <= 0; jj <= 0; sumA <= base[0]; sumB <= base[0];
                    end else begin uj <= uj + 1; uacc <= b1[uj + 1]; cs <= C_UMAC; end
                end
                C_INIT: begin
                    if (jj == 8'(H - 1)) begin
                        accA[row] <= sumA + bmin; accB[row] <= sumB + bmax; jj <= 0;
                        if (row == RW'(R - 1)) begin
                            cs <= C_SCAN; row <= 0; okv <= '0; grp_ok <= 1;
                        end else begin row <= row + 1; sumA <= base[row + 1]; sumB <= base[row + 1]; end
                    end else begin sumA <= sumA + bmin; sumB <= sumB + bmax; jj <= jj + 1; end
                end
                C_UPD: begin
                    accA[row] <= curA + WL'(t_ch) - bmin;
                    accB[row] <= curB + WL'(t_ch) - bmax;
                    if (row == RW'(R - 1)) begin
                        cs <= C_SCAN; row <= 0; steps <= steps + 1; okv <= '0; grp_ok <= 1;
                    end else row <= row + 1;
                end
                C_SCAN: begin
                    if (SCHEME == 0) begin
                        if (row_last_in_grp) begin okv[row_k] <= grp_ok && (curA > 0); grp_ok <= 1; end
                        else grp_ok <= grp_ok && (curA > 0);
                        if (row == RW'(R - 1)) cs <= C_SCAN2; else row <= row + 1;
                    end else begin
                        if (row == 0 || curB > max1) begin max2 <= (row == 0) ? curB : max1; max1 <= curB; amax <= row_k; end
                        else if (row == 1 || curB > max2) max2 <= curB;
                        if (row == RW'(R - 1)) begin cs <= C_SCAN2; row <= 0; end else row <= row + 1;
                    end
                end
                C_SCAN2: begin
                    if (SCHEME == 0) begin
                        for (int k = K - 1; k >= 0; k--)
                            if (okv[k] && !certified) begin certified <= 1; cert_class <= 4'(k); end
                        boxed <= 1; cs <= C_READY;
                    end else begin
                        if (!certified && curA > ((row_k == amax) ? max2 : max1)) begin certified <= 1; cert_class <= row_k; end
                        if (row == RW'(R - 1)) begin boxed <= 1; cs <= C_READY; end else row <= row + 1;
                    end
                end
                C_READY: if (step) begin
                    if (steps >= 8'(H) || step_h > U[steps]) contract_err <= 1;
                    else begin hs <= step_h; row <= 0; cs <= C_UPD; end
                end
                default: ;
            endcase
            if (contract_err) certified <= 0;
        end
    end
endmodule
