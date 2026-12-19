`timescale 1ns/1ps
// H2T-2 RV32M divide unit (spec h2t_arch §5.1, ADR-0032 H2T-2): div/divu/rem/remu on registered operands.
// Restoring division on magnitudes, two quotient bits per cycle (16 iterations), sign fix-up at the end.
// Divide by zero: quotient all ones, remainder = dividend (fast path, one cycle). Signed overflow (INT_MIN / -1) needs no
// special case: |INT_MIN| / 1 = 2^31, negated = INT_MIN, remainder 0, as the ISA requires.
// Handshake: `start` for one cycle while idle; `done` is a one-cycle pulse with `result` valid in the same cycle.
module h2t_div (
    input  logic        clk, rst, start,
    input  logic [1:0]  op,          // funct3[1:0]: 00 div, 01 divu, 10 rem, 11 remu
    input  logic [31:0] a, b,
    output logic        busy, done,
    output logic [31:0] result
);
    logic [31:0] result_q;
    logic [31:0] q, r, d;
    logic [4:0]  count;
    logic        neg_q, neg_r, want_rem;
    wire sign = !op[0];
    wire [31:0] mag_a = sign && a[31] ? -a : a;
    wire [31:0] mag_b = sign && b[31] ? -b : b;

    // Two restoring steps per cycle.
    wire [32:0] r1 = {r, q[31]};
    wire [32:0] s1 = r1 - {1'b0, d};
    wire        b1 = !s1[32];
    wire [31:0] r1n = b1 ? s1[31:0] : r1[31:0];
    wire [32:0] r2 = {r1n, q[30]};
    wire [32:0] s2 = r2 - {1'b0, d};
    wire        b2 = !s2[32];
    wire [31:0] r2n = b2 ? s2[31:0] : r2[31:0];
    wire [31:0] q2n = {q[29:0], b1, b2};

    always_ff @(posedge clk) begin
        if (rst) begin
            busy <= 0; done <= 0; result_q <= 0; q <= 0; r <= 0; d <= 0; count <= 0;
            neg_q <= 0; neg_r <= 0; want_rem <= 0;
        end else begin
            done <= 0;
            if (start && !busy) begin
                want_rem <= op[1];
                if (b == 0) begin
                    result_q <= op[1] ? a : 32'hffff_ffff;
                    done <= 1;
                end else begin
                    q <= mag_a; r <= 0; d <= mag_b; count <= 15; busy <= 1;
                    neg_q <= sign && (a[31] ^ b[31]);
                    neg_r <= sign && a[31];
                end
            end else if (busy) begin
                q <= q2n; r <= r2n;
                if (count == 0) begin
                    busy <= 0; done <= 1;
                    result_q <= want_rem ? (neg_r ? -r2n : r2n) : (neg_q ? -q2n : q2n);
                end else count <= count - 1;
            end
        end
    end
`ifdef RISCV_FORMAL_ALTOPS
    // riscv-formal alternative arithmetic (insns/insn_{div,divu,rem,remu}.v): same handshake and latency, result
    // (rs1 - rs2) ^ mask, so the BMC checks the control path, operand routing and write-back. The arithmetic itself is
    // covered by verify/h2t/div.py and the arch M suite. FV_MUTANT_DIV flips bit 0 (non-vacuity mutant).
    logic [31:0] alt_a, alt_b;
    logic [1:0] alt_op;
    always_ff @(posedge clk) if (start && !busy) begin alt_a <= a; alt_b <= b; alt_op <= op; end
    wire [31:0] alt_mask = alt_op == 0 ? 32'h7f8529ec : alt_op == 1 ? 32'h10e8fd70 :
                           alt_op == 2 ? 32'h8da68fa5 : 32'h3138d0e1;
`ifdef FV_MUTANT_DIV
    assign result = ((alt_a - alt_b) ^ alt_mask) ^ 32'd1;
`else
    assign result = (alt_a - alt_b) ^ alt_mask;
`endif
`else
    assign result = result_q;
`endif
endmodule
