`timescale 1ns/1ps
// Bounded formal harness for fv2_dot_engine (G2: E15/E16/E31-style properties).
// Small instance: AW = 6 (MEM_WORDS = 64). ALL descriptor inputs, start, abort, memory data and write backpressure
// are arbitrary EVERY cycle (exercises descriptor latching, invalid descriptors, aborts at any time).
// Properties:
//   P1 queue <= 4; P2 in-flight counter never wraps; P3 write payload stable while stalled;
//   P4 a job that completes normally wrote exactly M results and issued exactly G*M groups (latched G, M);
//   P5 no read while idle; P6 a rejected (error) job performs no memory access;
//   P7 after an abort is taken, no read or write until done; P8 exactly one done per accepted job (accept only when no job is open; done only for an open job).
module fv2_dot_engine_formal #(parameter bit DUAL = 1) (input logic clk);
    localparam int AW = 6;
    logic rst, start, abort;
    logic [10:0] groups, outputs;
    logic [AW-1:0] a_base, b_base, dst_base, a_stride, b_stride;
    logic [31:0] bias, ra_data, rb_data;
    logic w_ready;
    wire busy, done, accept, error, aborted, ra_en, rb_en, w_valid;
    wire [1:0] cause;
    wire [AW-1:0] ra_addr, rb_addr, w_addr;
    wire [31:0] w_data, cnt_busy, cnt_issue, cnt_stall_wq;
    wire [2:0] dbg_q_count, dbg_inflight;
    fv2_dot_engine #(.AW(AW), .DUAL(DUAL)) dut(.*);

    assign ra_data = $anyseq; assign rb_data = $anyseq; assign w_ready = $anyseq;
    assign start = $anyseq; assign abort = $anyseq;
    assign groups = $anyseq; assign outputs = $anyseq;
    assign a_base = $anyseq; assign b_base = $anyseq; assign dst_base = $anyseq;
    assign a_stride = $anyseq; assign b_stride = $anyseq; assign bias = $anyseq;
    always_comb begin            // keep jobs short enough to complete inside the bound (validity is NOT assumed)
        assume (groups <= 3);
        assume (outputs <= 3);
    end
    logic init = 1;
    always_ff @(posedge clk) init <= 0;
    assign rst = init;

    logic [7:0] writes, issued_groups, accepts, dones;
    logic [10:0] g_job, m_job;
    logic job, took_abort, outstanding;   // P8 uses a 1-bit flag: 8-bit accept/done counters wrapped after
                                          // 256 jobs and gave a spurious PDR counterexample at step 770 (G2 note)
    always_ff @(posedge clk) begin
        if (rst) begin writes <= 0; issued_groups <= 0; job <= 0; took_abort <= 0; accepts <= 0; dones <= 0; outstanding <= 0; end
        else begin
            if (accept) begin job <= 1; writes <= 0; issued_groups <= 0; took_abort <= 0; g_job <= groups; m_job <= outputs;
                              accepts <= accepts + 1; end
            else begin
                if (w_valid && w_ready) writes <= writes + 1;
                if (DUAL ? ra_en : rb_en) issued_groups <= issued_groups + 1;
                if (abort && busy) took_abort <= 1;
            end
            if (done) dones <= dones + 1;
            if (accept) outstanding <= 1; else if (done) outstanding <= 0;
        end
    end
    logic [31:0] last_wdata; logic [AW-1:0] last_waddr; logic last_stall, abort_seen;
    always_ff @(posedge clk) begin
        last_stall <= w_valid && !w_ready && !rst;
        last_wdata <= w_data; last_waddr <= w_addr;
        abort_seen <= !rst && (abort_seen ? !done : (abort && busy && !accept));
    end
    always_comb if (!rst) begin
        assert (dbg_q_count <= 4);                                           // P1
        assert (dbg_inflight <= 4);                                          // P2
        if (!busy) assert (!ra_en && !rb_en);                                // P5
        if (error) assert (!ra_en && !rb_en && !w_valid);                    // P6
        if (abort_seen) assert (!ra_en && !rb_en && !w_valid);               // P7 (cycles after the abort cycle)
        if (accept) assert (!outstanding);                                   // P8a no accept while a job is open
        if (done) assert (outstanding);                                      // P8b every done closes an accepted job
    end
    always_ff @(posedge clk) if (!rst && !init) begin
        if (last_stall && w_valid) assert (w_data == last_wdata && w_addr == last_waddr);           // P3
        if (done && job && !error && !aborted && !took_abort) begin                                   // P4
            assert (writes == m_job[7:0]);
            assert (issued_groups == g_job[7:0] * m_job[7:0]);
        end
    end
endmodule
