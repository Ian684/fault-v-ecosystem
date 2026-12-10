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

    localparam int LOADS = 1423, INPUTS = 1, RESULTS = 2;
    logic [31:0] load_addr[LOADS], load_word[LOADS], input_words[INPUTS];
    logic [31:0] value, status, level, stamp, word;
    integer sent;
    initial begin
        $readmemh("load_addr.hex", load_addr);
        $readmemh("load_word.hex", load_word);
        $readmemh("stream.hex", input_words);
        repeat (4) @(posedge clk);
        @(negedge clk); resetn = 1;
        axr(8'h3c, value); $display("V2_ID %08h", value);
        axr(8'h40, value); $display("V2_CAND %08h", value);
        axr(8'h44, value); $display("V2_PARAMS %08h", value);
        for (int boot = 0; boot < 2; boot++) begin
            axw(8'h00, 32'h2);
            for (int i = 0; i < LOADS; i++) begin
                axw(8'h08, load_addr[i]);
                axw(8'h0c, load_word[i]);
                do axr(8'h04, status); while (status[1]);
                if (status[7]) $fatal(1, "boot write rejected");
            end
            axw(8'h00, 32'h1);
            sent = 0;
            for (int poll = 0; poll < 20000000; poll++) begin
                if (sent < INPUTS) begin
                    axr(8'h14, level);
                    for (int b = 0; b < 64 && b < 512 - level && sent < INPUTS; b++) begin
                        axw(8'h10, input_words[sent]); sent++;
                    end
                end
                axr(8'h04, status);
                if (status[0]) break;
            end
            axr(8'h38, value);
            $display("V2_BOOT %0d %08h %08h", boot, status, value);
            axr(8'h20, level); $display("V2_LEVEL %0d %0d", boot, level);
            axr(8'h30, value); $display("V2_COUNT %0d %0d", boot, value);
            axr(8'h34, value); $display("V2_CONSUMED %0d %0d", boot, value);
            axr(8'h2c, value); $display("V2_CRC %0d %08h", boot, value);
            for (int i = 0; i < level; i++) begin
                axr(8'h18, stamp); axr(8'h1c, word);
                $display("V2_OUT %0d %0d %0d %08h", boot, i, stamp, word);
            end
        end
        $display("V2_DONE");
        $finish;
    end
    initial begin #40s; $fatal(1, "watchdog expired"); end
endmodule
