`timescale 1ns/1ps
// G5 (E15 for the G4 engine): bounded formal harness for fv2_dot_engine2. Small instance AW = 6; every descriptor
// field (incl. rq/relu/bias table/ring mode), start, abort, read data and w_ready are arbitrary EVERY cycle;
// only G <= 3 and M <= 5 are assumed so that jobs finish inside the bound (validity is NOT assumed).
//   P1 queue <= QD; P2 in-flight groups <= QD; P3 write payload stable while stalled;
//   P4 a normally completed job wrote exactly M (raw) or ceil(M/4) (rq) words and issued G*ceil(M/P) data cycles;
//   P5 no access while idle; P6 an error job performs no access; P7 after an abort, no access until done;
//   P8 accept only when no job is open, done only for an open job;
//   P9 ring mode: every B read lies in [b_lim - b_wrap, b_lim).
// The engine validates and runs the descriptor sampled three cycles before accept (G5 staging); the harness binds to it.
module engine2_formal #(parameter int P = 1) (input logic clk);
    localparam int AW = 6, QD = 8;
    logic rst, start, abort, bias_tbl, rq, relu, w_ready;
    logic [AW-1:0] a_base, b_base, dst_base, a_stride, b_stride, bias_base;
    logic [AW:0] b_lim, b_wrap;
    logic [10:0] groups, outputs; logic [31:0] bias; logic [15:0] rq_m; logic [4:0] rq_sh;
    logic [P*32-1:0] ra_data; logic [31:0] rb_data;
    wire busy, done, accept, error, aborted, rb_en, w_valid; wire [2:0] cause;
    wire [P-1:0] ra_en; wire [P*AW-1:0] ra_addr; wire [AW-1:0] rb_addr, w_addr; wire [31:0] w_data;
    wire [31:0] cnt_busy, cnt_issue, cnt_bias, cnt_stall_wq; wire [3:0] dbg_q_count, dbg_inflight;
    fv2_dot_engine2 #(.AW(AW), .P(P), .QD(QD)) dut(.*);
    assign ra_data = $anyseq; assign rb_data = $anyseq; assign w_ready = $anyseq; assign start = $anyseq;
    assign abort = $anyseq; assign groups = $anyseq; assign outputs = $anyseq; assign a_base = $anyseq;
    assign b_base = $anyseq; assign dst_base = $anyseq; assign a_stride = $anyseq; assign b_stride = $anyseq;
    assign bias_base = $anyseq; assign b_lim = $anyseq; assign b_wrap = $anyseq; assign bias = $anyseq;
    assign bias_tbl = $anyseq; assign rq = $anyseq; assign relu = $anyseq; assign rq_m = $anyseq; assign rq_sh = $anyseq;
    always_comb begin assume (groups <= 3); assume (outputs <= 5); end   // hence also for the staged copies
    logic init = 1; always_ff @(posedge clk) init <= 0;
    assign rst = init;

    logic [7:0] writes, issued; logic [10:0] g_job, m_job; logic rq_job, job, took_abort, open_job;
    logic ring_job; logic [AW:0] lim_job, wrap_job;
    // the engine runs the descriptor sampled 3 cycles before accept (G5 staging): bind the job to those values
    logic [10:0] g1, g2, g3, m1, m2, m3; logic rq1, rq2, rq3; logic [AW:0] l1, l2, l3, w1, w2, w3;
    always_ff @(posedge clk) begin
        g1 <= groups; g2 <= g1; g3 <= g2; m1 <= outputs; m2 <= m1; m3 <= m2; rq1 <= rq; rq2 <= rq1; rq3 <= rq2;
        l1 <= b_lim; l2 <= l1; l3 <= l2; w1 <= b_wrap; w2 <= w1; w3 <= w2;
    end
    always_ff @(posedge clk) begin
        if (rst) begin writes <= 0; issued <= 0; job <= 0; took_abort <= 0; open_job <= 0; ring_job <= 0; end
        else begin
            if (accept) begin
                job <= 1; writes <= 0; issued <= 0; took_abort <= 0; g_job <= g3; m_job <= m3; rq_job <= rq3;
                ring_job <= w3 != 0; lim_job <= l3; wrap_job <= w3;
            end else begin
                if (w_valid && w_ready) writes <= writes + 1;
                if (rb_en) issued <= issued + 1;           // one B read per data cycle
                if (abort && busy) took_abort <= 1;
            end
            if (accept) open_job <= 1; else if (done) open_job <= 0;
        end
    end
    logic [31:0] last_wdata; logic [AW-1:0] last_waddr; logic last_stall, abort_seen;
    always_ff @(posedge clk) begin
        last_stall <= w_valid && !w_ready && !rst;
        last_wdata <= w_data; last_waddr <= w_addr;
        abort_seen <= !rst && (abort_seen ? !done : (abort && busy && !accept));
    end
    wire [10:0] ngr = (P == 4) ? ((m_job + 11'd3) >> 2) : m_job;
    wire [10:0] nwr = rq_job ? ((m_job + 11'd3) >> 2) : m_job;
    always_comb if (!rst) begin
        assert (dbg_q_count <= QD);                                               // P1
        assert (dbg_inflight <= QD);                                              // P2
        if (!busy) assert (ra_en == 0 && !rb_en);                                 // P5
        if (error) assert (ra_en == 0 && !rb_en && !w_valid);                     // P6
        if (abort_seen) assert (ra_en == 0 && !rb_en && !w_valid);                // P7
        if (accept) assert (!open_job);                                           // P8a
        if (done) assert (open_job);                                              // P8b
        if (rb_en && ring_job && !accept) assert ((AW+1)'(rb_addr) < lim_job && (AW+1)'(rb_addr) >= lim_job - wrap_job);   // P9
    end
    always_ff @(posedge clk) if (!rst && !init) begin
        if (last_stall && w_valid) assert (w_data == last_wdata && w_addr == last_waddr);   // P3
        if (done && job && !error && !aborted && !took_abort) begin                          // P4
            assert (writes == nwr[7:0]);
            assert (issued == 8'(g_job * ngr));
        end
    end
    // LAB06 reachability witness: FAIL = reachable under the harness assumptions
    logic [AW-1:0] prev_rb; logic prev_rb_v;
    always_ff @(posedge clk) begin
        if (rst || accept) prev_rb_v <= 0; else if (rb_en) begin prev_rb <= rb_addr; prev_rb_v <= 1; end
    end
    always_ff @(posedge clk) if (!rst && !init) assert (!(done && job && !error && !aborted && !took_abort && !rq_job && g_job >= 2 && m_job >= 2));
endmodule
