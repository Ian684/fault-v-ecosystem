`timescale 1ns/1ps
// Fault-V 2.0 G8 board payload (PYNQ-Z2 PL, one clock = PS FCLK0). The same wrapper bounds every candidate:
// an AXI4-Lite slave on PS M_AXI_GP0 that exposes
//   - the 1.0 boot port (IMEM / DMEM / scratchpad loader, only while the SoC is held in reset),
//   - an input FIFO feeding the SoC sensor port (sin_valid/sin_ready),
//   - an output FIFO capturing every result word (sout_valid) with its cycle stamp,
//   - hardware receipts: CRC-32 (zlib) and count of every result word the SoC produced, input words consumed,
//     a 64-bit run-cycle counter and sequencer-busy cycles.
// The bus never stalls: a write that cannot be taken (input FIFO full, boot port busy or bad boot address) is
// dropped and sets a sticky error bit, so a host bug cannot hang the PS. Reads of OUT_DATA pop the output FIFO.
// Register map (byte offsets):
//   0x00 CTRL  RW  [0] run (0 = SoC held in reset), [1] W1: clear FIFOs, counters, CRC and sticky errors
//   0x04 STAT  R   [0] halted [1] boot_busy [2] in_full [3] out_nonempty [4] seq_busy [5] in_overflow
//                  [6] out_overflow [7] boot_error [8] run [9] btn_reset [23:16] halt_cause
//   0x08 BOOT_ADDR RW   0x0C BOOT_DATA W (starts one boot write; SoC must be in reset)
//   0x10 IN_DATA W (push)   0x14 IN_LEVEL R   0x18 OUT_TS R (head stamp)   0x1C OUT_DATA R (head word, pops)
//   0x20 OUT_LEVEL R   0x24 CYCLE_LO R   0x28 CYCLE_HI R (latched when CYCLE_LO is read)
//   0x2C OUT_CRC R   0x30 OUT_COUNT R   0x34 IN_CONSUMED R   0x38 PROGRAM_STATUS R   0x3C ID R = 0xF2B0_0100
//   0x40 CAND_ID R   0x44 PARAMS R {CPU_REQ_DEC, SEQ_W[6:0], SEQ_QD[7:0], SEQ_P[2:0], CPU_REQ_REG, SEQ_CERT, V1SOC, IN_AW[4:0], OUT_AW[4:0]}
//   0x48 SEQ_BUSY_CYCLES R   0x4C IN_PUSHED R
module fv2_board_impl #(
    parameter logic [31:0] CAND_ID = 32'h0,
    parameter int SEQ_P = 1, parameter bit SEQ_CERT = 0, parameter int SEQ_W = 16, parameter int SEQ_QD = 8,
    parameter int SEQ_CSCHEME = 0, parameter int DMEM_DELAY = 1, parameter bit CPU_REQ_REG = 0, parameter bit CPU_REQ_DEC = 0,
    parameter bit V1SOC = 0,                    // 1: the 1.0 reference SoC (no stream port; build-only baseline)
    parameter int IN_AW = 9, parameter int OUT_AW = 8, parameter int UART_CLKS_PER_BIT = 434
) (
    input  logic clk, resetn,
    input  logic [7:0] s_axi_awaddr, input logic s_axi_awvalid, output logic s_axi_awready,
    input  logic [31:0] s_axi_wdata, input logic [3:0] s_axi_wstrb, input logic s_axi_wvalid, output logic s_axi_wready,
    output logic [1:0] s_axi_bresp, output logic s_axi_bvalid, input logic s_axi_bready,
    input  logic [7:0] s_axi_araddr, input logic s_axi_arvalid, output logic s_axi_arready,
    output logic [31:0] s_axi_rdata, output logic [1:0] s_axi_rresp, output logic s_axi_rvalid, input logic s_axi_rready,
    input  logic btn_reset,
    output logic [3:0] led,
    output logic uart_tx
);
    localparam logic [31:0] ID = 32'hF2B0_0100;
    // ---------------- control / status ----------------
    logic run, clr, in_ovf, out_ovf, boot_err;
    (* ASYNC_REG = "TRUE" *) logic [1:0] btn_s;
    always_ff @(posedge clk) btn_s <= {btn_s[0], btn_reset};
    wire soc_rst = !resetn || !run || btn_s[1];

    // ---------------- SoC ----------------
    logic boot_valid, boot_ready, halted, sin_valid, sin_ready, sout_valid, seq_busy;
    logic [31:0] boot_addr, boot_wdata, program_status, sin_data, sout_data;
    fault_v_pkg::halt_cause_t halt_cause;
    logic [3:0] gpio_out;
    generate if (V1SOC) begin : g_soc
        fault_v_soc #(.DMEM_DELAY(DMEM_DELAY), .UART_CLKS_PER_BIT(UART_CLKS_PER_BIT)) u_soc(
            .clk, .rst(soc_rst), .boot_valid, .boot_addr, .boot_wdata, .boot_wstrb(4'hf), .boot_ready,
            .gpio_in(2'b0), .uart_rx(1'b1), .gpio_out, .uart_tx, .program_status, .halted, .halt_cause,
            .fault_pc(), .fault_addr(), .pc(), .state(), .retire_valid(), .retire_rd_we(), .retire_pc(),
            .retire_instruction(), .retire_rd_data(), .retire_rd_addr());
        assign sin_ready = 1'b0; assign sout_valid = 1'b0; assign sout_data = '0; assign seq_busy = 1'b0;
    end else begin : g_soc
        fault_v_soc #(.DMEM_DELAY(DMEM_DELAY), .UART_CLKS_PER_BIT(UART_CLKS_PER_BIT), .SEQ_P(SEQ_P),
                      .SEQ_CERT(SEQ_CERT), .SEQ_W(SEQ_W), .SEQ_QD(SEQ_QD), .SEQ_CSCHEME(SEQ_CSCHEME),
                      .CPU_REQ_REG(CPU_REQ_REG), .CPU_REQ_DEC(CPU_REQ_DEC)) u_soc(
            .clk, .rst(soc_rst), .boot_valid, .boot_addr, .boot_wdata, .boot_wstrb(4'hf), .boot_ready,
            .gpio_in(2'b0), .uart_rx(1'b1), .gpio_out, .uart_tx, .program_status, .halted, .halt_cause,
            .fault_pc(), .fault_addr(), .pc(), .state(), .retire_valid(), .retire_rd_we(), .retire_pc(),
            .retire_instruction(), .retire_rd_data(), .retire_rd_addr(),
            .sin_valid, .sin_data, .sin_ready, .sout_valid, .sout_data, .seq_busy);
    end endgenerate

    // ---------------- input FIFO (LUT RAM, first-word fall-through) ----------------
    logic [31:0] in_mem [2**IN_AW];
    logic [IN_AW:0] in_wp, in_rp;
    wire [IN_AW:0] in_level = in_wp - in_rp;
    wire in_full = in_level[IN_AW];
    assign sin_valid = !soc_rst && (in_level != 0);
    assign sin_data = in_mem[in_rp[IN_AW-1:0]];
    logic in_push; logic [31:0] in_word;

    // ---------------- output FIFO (data + cycle stamp) ----------------
    logic [63:0] out_mem [2**OUT_AW];
    logic [OUT_AW:0] out_wp, out_rp;
    wire [OUT_AW:0] out_level = out_wp - out_rp;
    wire out_full = out_level[OUT_AW];
    wire [63:0] out_head = out_mem[out_rp[OUT_AW-1:0]];
    logic out_pop;

    // ---------------- receipts ----------------
    logic [63:0] cycles; logic [31:0] cyc_hi_l, out_crc, out_count, in_consumed, in_pushed, busy_cycles;
    function automatic logic [31:0] crc32_word(input logic [31:0] c, input logic [31:0] d);   // zlib, LSB first
        logic [31:0] r; r = c;
        for (int i = 0; i < 32; i++) r = (r[0] ^ d[i]) ? (r >> 1) ^ 32'hEDB88320 : (r >> 1);
        return r;
    endfunction

    // ---------------- boot port ----------------
    logic boot_busy; logic [7:0] boot_tmo;
    function automatic logic boot_addr_ok(input logic [31:0] a);
        return (a < 32'h0000_4000) || (a >= 32'h1000_0000 && a < 32'h1000_4000) || (a >= 32'h1001_0000 && a < 32'h1001_1000);
    endfunction

    // ---------------- AXI4-Lite ----------------
    wire wr_go = s_axi_awvalid && s_axi_wvalid && !s_axi_bvalid;
    wire rd_go = s_axi_arvalid && !s_axi_rvalid;
    assign s_axi_awready = wr_go;
    assign s_axi_wready = wr_go;
    assign s_axi_arready = rd_go;
    assign s_axi_bresp = 2'b00;
    assign s_axi_rresp = 2'b00;
    wire [5:0] wa = s_axi_awaddr[7:2], ra = s_axi_araddr[7:2];
    wire [31:0] params = {1'(CPU_REQ_DEC), 7'(SEQ_W), 8'(SEQ_QD), 3'(SEQ_P), 1'(CPU_REQ_REG), 1'(SEQ_CERT), 1'(V1SOC), 5'(IN_AW), 5'(OUT_AW)};
    wire [31:0] stat = {8'd0, 8'(halt_cause), 6'd0, btn_s[1], run, boot_err, out_ovf, in_ovf, seq_busy,
                        out_level != 0, in_full, boot_busy, halted};

    always_comb begin
        in_push = wr_go && wa == 6'h04;
        in_word = s_axi_wdata;
        out_pop = rd_go && ra == 6'h07 && out_level != 0;
    end

    always_ff @(posedge clk) begin
        if (in_push && !in_full) in_mem[in_wp[IN_AW-1:0]] <= in_word;
        if (sout_valid && !out_full) out_mem[out_wp[OUT_AW-1:0]] <= {cycles[31:0], sout_data};
    end

    always_ff @(posedge clk) begin
        if (!resetn) begin
            run <= 0; clr <= 0; in_ovf <= 0; out_ovf <= 0; boot_err <= 0; boot_busy <= 0; boot_valid <= 0;
            boot_tmo <= 0; boot_addr <= 0; boot_wdata <= 0; in_wp <= 0; in_rp <= 0; out_wp <= 0; out_rp <= 0;
            cycles <= 0; cyc_hi_l <= 0; out_crc <= 32'hFFFF_FFFF; out_count <= 0; in_consumed <= 0; in_pushed <= 0;
            busy_cycles <= 0; s_axi_bvalid <= 0; s_axi_rvalid <= 0; s_axi_rdata <= 0;
        end else begin
            clr <= 0;
            // ---- write channel ----
            if (s_axi_bvalid && s_axi_bready) s_axi_bvalid <= 0;
            if (wr_go) begin
                s_axi_bvalid <= 1;
                case (wa)
                    6'h00: begin run <= s_axi_wdata[0]; clr <= s_axi_wdata[1]; end
                    6'h02: boot_addr <= s_axi_wdata;
                    6'h03: if (boot_busy || !soc_rst || !boot_addr_ok(boot_addr)) boot_err <= 1;
                           else begin boot_wdata <= s_axi_wdata; boot_valid <= 1; boot_busy <= 1; boot_tmo <= 0; end
                    6'h04: if (in_full) in_ovf <= 1; else in_pushed <= in_pushed + 1;
                    default: ;
                endcase
            end
            // ---- boot handshake (valid held until ready; timeout -> error) ----
            if (boot_busy) begin
                boot_tmo <= boot_tmo + 1;
                if (boot_ready) begin boot_valid <= 0; boot_busy <= 0; end
                else if (&boot_tmo) begin boot_valid <= 0; boot_busy <= 0; boot_err <= 1; end
            end
            // ---- FIFOs ----
            if (in_push && !in_full) in_wp <= in_wp + 1;
            if (sin_valid && sin_ready) begin in_rp <= in_rp + 1; in_consumed <= in_consumed + 1; end
            if (sout_valid) begin
                if (out_full) out_ovf <= 1; else out_wp <= out_wp + 1;
                out_crc <= crc32_word(out_crc, sout_data); out_count <= out_count + 1;
            end
            if (out_pop) out_rp <= out_rp + 1;
            if (!soc_rst) cycles <= cycles + 1;
            if (seq_busy) busy_cycles <= busy_cycles + 1;
            // ---- read channel ----
            if (s_axi_rvalid && s_axi_rready) s_axi_rvalid <= 0;
            if (rd_go) begin
                s_axi_rvalid <= 1;
                case (ra)
                    6'h00: s_axi_rdata <= {30'd0, 1'b0, run};
                    6'h01: s_axi_rdata <= stat;
                    6'h02: s_axi_rdata <= boot_addr;
                    6'h05: s_axi_rdata <= 32'(in_level);
                    6'h06: s_axi_rdata <= out_head[63:32];
                    6'h07: s_axi_rdata <= (out_level != 0) ? out_head[31:0] : 32'hDEAD_0000;
                    6'h08: s_axi_rdata <= 32'(out_level);
                    6'h09: begin s_axi_rdata <= cycles[31:0]; cyc_hi_l <= cycles[63:32]; end
                    6'h0A: s_axi_rdata <= cyc_hi_l;
                    6'h0B: s_axi_rdata <= ~out_crc;
                    6'h0C: s_axi_rdata <= out_count;
                    6'h0D: s_axi_rdata <= in_consumed;
                    6'h0E: s_axi_rdata <= program_status;
                    6'h0F: s_axi_rdata <= ID;
                    6'h10: s_axi_rdata <= CAND_ID;
                    6'h11: s_axi_rdata <= params;
                    6'h12: s_axi_rdata <= busy_cycles;
                    6'h13: s_axi_rdata <= in_pushed;
                    default: s_axi_rdata <= 32'd0;
                endcase
            end
            // ---- clear (one cycle after the CTRL write; FIFO pointers, receipts, sticky errors) ----
            if (clr) begin
                in_wp <= 0; in_rp <= 0; out_wp <= 0; out_rp <= 0; in_ovf <= 0; out_ovf <= 0; boot_err <= 0;
                cycles <= 0; out_crc <= 32'hFFFF_FFFF; out_count <= 0; in_consumed <= 0; in_pushed <= 0; busy_cycles <= 0;
            end
        end
    end

    assign led = {boot_err | in_ovf | out_ovf | (halted & run), seq_busy, halted, run};
endmodule
