module tb_board #(parameter int SEQ_P = 1, parameter bit SEQ_CERT = 0, parameter int SEQ_W = 16,
                  parameter int SEQ_QD = 8, parameter int DMEM_DELAY = 1, parameter bit CPU_REQ_REG = 0, parameter bit CPU_REQ_DEC = 0, parameter int HOP_WORDS = 64,
                  parameter int SEED = 1);
    logic clk = 0; always #5 clk = ~clk;
    logic resetn = 0;
    logic [7:0] awaddr, araddr; logic awvalid = 0, wvalid = 0, bready = 0, arvalid = 0, rready = 0;
    logic [31:0] wdata; wire awready, wready, bvalid, arready, rvalid; wire [1:0] bresp, rresp; wire [31:0] rdata;
    wire [3:0] led; wire uart_tx;
    fv2_board_impl #(.CAND_ID(32'd4), .SEQ_P(SEQ_P), .SEQ_CERT(SEQ_CERT), .SEQ_W(SEQ_W), .SEQ_QD(SEQ_QD),
                     .DMEM_DELAY(DMEM_DELAY), .CPU_REQ_REG(CPU_REQ_REG), .CPU_REQ_DEC(CPU_REQ_DEC)) dut(
        .clk, .resetn, .s_axi_awaddr(awaddr), .s_axi_awvalid(awvalid), .s_axi_awready(awready), .s_axi_wdata(wdata),
        .s_axi_wstrb(4'hf), .s_axi_wvalid(wvalid), .s_axi_wready(wready), .s_axi_bresp(bresp), .s_axi_bvalid(bvalid),
        .s_axi_bready(bready), .s_axi_araddr(araddr), .s_axi_arvalid(arvalid), .s_axi_arready(arready),
        .s_axi_rdata(rdata), .s_axi_rresp(rresp), .s_axi_rvalid(rvalid), .s_axi_rready(rready),
        .btn_reset(1'b0), .led, .uart_tx);
    int unsigned rs = SEED;
    function automatic int rnd(input int n); rs = rs * 1103515245 + 12345; return (rs >> 16) % n; endfunction
    // AXI-Lite master: address and data may arrive in either order / together; responses stalled at random.
    task automatic axw(input logic [7:0] a, input logic [31:0] d);
        int m; m = rnd(3);
        @(negedge clk);
        if (m != 1) begin awvalid = 1; awaddr = a; end
        if (m != 2) begin wvalid = 1; wdata = d; end
        if (m == 1) begin repeat (rnd(3)) @(negedge clk); awvalid = 1; awaddr = a; end
        if (m == 2) begin repeat (rnd(3)) @(negedge clk); wvalid = 1; wdata = d; end
        do @(posedge clk); while (!(awready && wready));
        @(negedge clk); awvalid = 0; wvalid = 0;
        repeat (rnd(3)) @(negedge clk);
        bready = 1; do @(posedge clk); while (!bvalid);
        if (bresp != 0) $display("ERROR bresp");
        @(negedge clk); bready = 0;
    endtask
    task automatic axr(input logic [7:0] a, output logic [31:0] d);
        @(negedge clk); arvalid = 1; araddr = a;
        do @(posedge clk); while (!arready);
        @(negedge clk); arvalid = 0;
        repeat (rnd(3)) @(negedge clk);
        rready = 1; do @(posedge clk); while (!rvalid);
        d = rdata; if (rresp != 0) $display("ERROR rresp");
        @(negedge clk); rready = 0;
    endtask

    localparam int WORDS = 852;
    logic [31:0] image[WORDS];
    logic [31:0] id, cand, value, status, level, stamp, fifo_crc;
    localparam bit TELEMETRY = 1;
    localparam int RESULTS = 12, INPUT_WORDS = 5882;
    localparam logic [31:0] EXPECTED [RESULTS] = '{32'h00000b8b, 32'h0000093e, 32'hffffef9b, 32'h00000665, 32'h000006b1, 32'h00000646, 32'hfffff957, 32'hfffff277, 32'hfffff99a, 32'h00000503, 32'h00000000, 32'h0000004e};
    logic [31:0] input_words[INPUT_WORDS > 0 ? INPUT_WORDS : 1];
    integer sent;
    logic [31:0] in_level;
    initial begin
        $readmemh("sdk.hex", image);
        if (INPUT_WORDS > 0) $readmemh("stream.hex", input_words);
        repeat (4) @(posedge clk);
        @(negedge clk); resetn = 1;
        axr(8'h3c, id);
        axr(8'h40, cand);
        if (id != 32'hF2B00100 || cand != 4) $fatal(1, "wrong K4 identity");
        for (int boot=0; boot<2; boot++) begin
            axw(8'h00, 32'h2);
            for (int i=0; i<WORDS; i++) begin
                axw(8'h08, 4*i);
                axw(8'h0c, image[i]);
                do axr(8'h04, status); while (status[1]);
                if (status[7]) $fatal(1, "boot write rejected");
            end
            axw(8'h00, 32'h1);
            sent = 0;
            for (int poll=0; poll<2000000; poll++) begin
                if (sent < INPUT_WORDS) begin
                    axr(8'h14, in_level);
                    for (int batch=0; batch<128 && batch<512-in_level && sent<INPUT_WORDS; batch++) begin
                        axw(8'h10, input_words[sent]);
                        sent++;
                    end
                end
                if (INPUT_WORDS > 0 && sent == INPUT_WORDS) repeat (256) @(posedge clk);
                axr(8'h04, status);
                if (status[0]) break;
            end
            if (!status[0])
                $display("SDK_K4_STALLED sent=%0d pc=%08h", sent, dut.g_soc.u_soc.pc);
            axr(8'h38, value);
            $display("SDK_K4 %0d %08h %08h", boot, status, value);
            if (!status[0] || status[7:5] != 0 || status[23:16] != 9 || value != 1)
                $fatal(1, "SDK firmware did not halt with success");
            if (TELEMETRY) begin
                axr(8'h20, level);
                if (level != RESULTS) $fatal(1, "unexpected FIFO output length");
                axr(8'h34, value);
                if (value != INPUT_WORDS) $fatal(1, "unexpected consumed input words");
                axr(8'h2c, fifo_crc);
                $display("SDK_K4_CRC %0d %08h", boot, fifo_crc);
                for (int i=0; i<RESULTS; i++) begin
                    axr(8'h18, stamp);
                    axr(8'h1c, value);
                    $display("SDK_K4_FIFO %0d %0d %0d %08h", boot, i, stamp, value);
                    if (value != EXPECTED[i]) $fatal(1, "incorrect FIFO telemetry");
                end
            end
        end
        $display("SDK_K4_DONE");
        $finish;
    end
    initial begin
        #4000000000;
        $fatal(1, "watchdog expired");
    end
endmodule
