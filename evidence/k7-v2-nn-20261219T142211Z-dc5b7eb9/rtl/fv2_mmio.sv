`timescale 1ns/1ps
// Fault-V 2.0 G7 MMIO blocks (ADR-0022, ABI v1 in spec/abi_v1.md). Both use the 1.0 IO request/response protocol.
//
// fv2_seq_mmio @ 0x2000_1000 (4 KiB page), word accesses only:
//   +0x000..0x3FC  W  config word cfg_addr = offset[9:2]  (sequencer accepts it only when idle or in error)
//   +0x400         W  command {op[21:20], id[19:16], arg[15:0]}; the store completes when the sequencer accepts it
//   +0x404         W  cancel (any value)
//   +0x408         W  certificate table address latch;  +0x40C W certificate table data (writes the latched address)
//   +0x800..0xBFC  R  status word stat_addr = offset[9:2] (see fv2_seq)
// fv2_stream_io @ 0x2000_2000:
//   +0x0  R  next input word (4 int8 samples); the load waits while the FIFO is empty
//   +0x4  R  number of words available
//   +0x8  W  result word (testbench / host log)
module fv2_seq_mmio #(parameter int W = 16, parameter bit CERT_EN = 0) (
    input  logic        clk, rst,
    input  logic        req_valid, req_write,
    output logic        req_ready,
    input  logic [31:0] req_addr, req_wdata,
    input  logic [3:0]  req_wstrb,
    output logic        rsp_valid,
    input  logic        rsp_ready,
    output logic [31:0] rsp_data,
    output logic        rsp_err,
    // sequencer side
    output logic [1:0]  irq_ack,
    output logic        cfg_we,
    output logic [7:0]  cfg_addr,
    output logic [31:0] cfg_wdata,
    output logic        cmd_valid,
    input  logic        cmd_ready,
    output logic [1:0]  cmd_op,
    output logic [3:0]  cmd_id,
    output logic [W-1:0] cmd_arg,
    output logic        cancel,
    output logic        cert_we,
    output logic [15:0] cert_addr,
    output logic [31:0] cert_wdata,
    output logic [7:0]  stat_addr,
    input  logic [31:0] stat_rdata
);
    wire [11:0] off = req_addr[11:0];
    logic pend_cmd, rsp_stat;                 // rsp_stat: the pending response is a status read (data = stat_rdata)
    logic [31:0] rsp_data_r;
    assign rsp_data = rsp_stat ? stat_rdata : rsp_data_r;
    assign req_ready = !rst && !rsp_valid && !pend_cmd;
    wire fire = req_valid && req_ready;
    assign irq_ack = (fire && req_write && off == 12'h410 && req_wstrb == 4'hf) ? req_wdata[1:0] : 2'b0;
    always_ff @(posedge clk) begin
        if (rst) begin
            rsp_valid <= 0; rsp_err <= 0; rsp_data_r <= 0; rsp_stat <= 0; cfg_we <= 0; cmd_valid <= 0; pend_cmd <= 0;
            cancel <= 0; cert_we <= 0; cert_addr <= 0; stat_addr <= 0;
        end else begin
            cfg_we <= 0; cancel <= 0; cert_we <= 0;
            if (rsp_valid && rsp_ready) rsp_valid <= 0;
            if (pend_cmd && cmd_valid && cmd_ready) begin cmd_valid <= 0; pend_cmd <= 0; rsp_valid <= 1; end
            if (fire) begin
                rsp_err <= req_wstrb != 4'hf && req_write;
                rsp_data_r <= 0; rsp_stat <= 0;
                if (req_write) begin
                    if (off < 12'h400) begin
                        // One outstanding transaction. No command can start before cfg_we is sampled.
                        if (cmd_ready) begin cfg_we <= 1; cfg_addr <= off[9:2]; cfg_wdata <= req_wdata; end
                        else rsp_err <= 1;
                        rsp_valid <= 1;
                    end
                    else if (off == 12'h400) begin
                        cmd_valid <= 1; pend_cmd <= 1; cmd_op <= req_wdata[21:20]; cmd_id <= req_wdata[19:16];
                        cmd_arg <= req_wdata[W-1:0];
                    end
                    else if (off == 12'h404) begin cancel <= 1; rsp_valid <= 1; end
                    else if (off == 12'h410) rsp_valid <= 1;
                    else if (CERT_EN && off == 12'h408) begin cert_addr <= req_wdata[15:0]; rsp_valid <= 1; end
                    else if (CERT_EN && off == 12'h40C) begin cert_we <= 1; cert_wdata <= req_wdata; rsp_valid <= 1; end
                    else begin rsp_err <= 1; rsp_valid <= 1; end
                end else begin
                    if (off >= 12'h800 && off < 12'hC00) begin stat_addr <= off[9:2]; rsp_stat <= 1; rsp_valid <= 1; end
                    else begin rsp_err <= 1; rsp_valid <= 1; end
                end
            end
        end
    end
endmodule

module fv2_stream_io #(parameter int DEPTH = 64) (
    input  logic        clk, rst,
    input  logic        req_valid, req_write,
    output logic        req_ready,
    input  logic [31:0] req_addr, req_wdata,
    input  logic [3:0]  req_wstrb,
    output logic        rsp_valid,
    input  logic        rsp_ready,
    output logic [31:0] rsp_data,
    output logic        rsp_err,
    // sensor side (input FIFO) and result side
    input  logic        sin_valid,
    input  logic [31:0] sin_data,
    output logic        sin_ready,
    output logic        sout_valid,
    output logic [31:0] sout_data,
    output logic        sin_avail          // H2T-3 PLIC source 3: input FIFO holds at least one word
);
    localparam int AWD = $clog2(DEPTH);
    logic [31:0] fifo [DEPTH];
    logic [AWD:0] cnt; logic [AWD-1:0] rp, wp;
    logic pend_pop;
    assign sin_ready = cnt < DEPTH;
    assign sin_avail = cnt != 0;
    wire push = sin_valid && sin_ready;
    wire pop = pend_pop && cnt != 0;
    assign req_ready = !rst && !rsp_valid && !pend_pop;
    wire fire = req_valid && req_ready;
    always_ff @(posedge clk) begin
        if (rst) begin
            cnt <= 0; rp <= 0; wp <= 0; pend_pop <= 0; rsp_valid <= 0; rsp_err <= 0; rsp_data <= 0; sout_valid <= 0;
        end else begin
            sout_valid <= 0;
            if (rsp_valid && rsp_ready) rsp_valid <= 0;
            if (push) begin fifo[wp] <= sin_data; wp <= wp + 1; end
            cnt <= cnt + push - pop;
            if (pop) begin rsp_data <= fifo[rp]; rp <= rp + 1; pend_pop <= 0; rsp_valid <= 1; end
            if (fire) begin
                rsp_err <= 0; rsp_data <= 0;
                case (req_addr[3:0])
                    4'h0: if (!req_write) pend_pop <= 1; else begin rsp_err <= 1; rsp_valid <= 1; end
                    4'h4: begin rsp_data <= 32'(cnt); rsp_err <= req_write; rsp_valid <= 1; end
                    4'h8: begin
                        if (req_write) begin sout_valid <= 1; sout_data <= req_wdata; end else rsp_err <= 1;
                        rsp_valid <= 1;
                    end
                    default: begin rsp_err <= 1; rsp_valid <= 1; end
                endcase
            end
        end
    end
endmodule
