    // Body of the bench for tests/run_v2_timed.py; the runner puts it behind the header of the hardware's tb_board.sv.
    // Loads the image over AXI, keeps the input FIFO filled and folds every retirement (cycle, pc, instruction,
    // destination, value) into a hash. The cycle is the board's own run counter.
    localparam int LOADS = 9216;
    logic [31:0] load_addr[LOADS], load_word[LOADS], input_words[65536];
    logic [31:0] value, status, level;
    integer sent, inputs, results, step, last;
    logic [31:0] retired = 0;
    logic [63:0] hash = 64'hcbf29ce484222325, next_hash;

    function automatic logic [63:0] mix(input logic [63:0] sum, input logic [31:0] word);
        return (sum ^ {32'b0, word}) * 64'h00000100000001b3;
    endfunction
    assign next_hash = mix(mix(mix(mix(mix(hash, dut.cycles[31:0]), `SOC.retire_pc), `SOC.retire_instruction),
                               {27'b0, `SOC.retire_rd_we ? `SOC.retire_rd_addr : 5'd0}),
                           `SOC.retire_rd_we ? `SOC.retire_rd_data : 32'd0);
    always @(posedge clk) if (resetn && !dut.soc_rst && `SOC.retire_valid && retired < last) begin
        hash <= next_hash;
        retired <= retired + 1;
        if ((retired + 1) % step == 0 || retired + 1 == last)
            $display("V2_STEP %0d %0d %016h", retired + 1, dut.cycles[31:0], next_hash);
    end

    initial begin
        if (!$value$plusargs("inputs=%d", inputs) || !$value$plusargs("last=%d", last) || !$value$plusargs("step=%d", step))
            $fatal(1, "plusargs");
        $readmemh("load_addr.hex", load_addr);
        $readmemh("load_word.hex", load_word);
        $readmemh("stream.hex", input_words, 0, inputs - 1);
        repeat (4) @(posedge clk);
        @(negedge clk); resetn = 1;
        axw(8'h00, 32'h2);
        for (int i = 0; i < LOADS; i++) begin
            axw(8'h08, load_addr[i]);
            axw(8'h0c, load_word[i]);
            do axr(8'h04, status); while (status[1]);
            if (status[7]) $fatal(1, "boot write rejected");
        end
        for (sent = 0; sent < inputs && sent < 500; sent++) axw(8'h10, input_words[sent]);
        axw(8'h00, 32'h1);
        while (retired < last) begin
            axr(8'h14, level);
            for (int free = 500 - level; free > 0 && sent < inputs; free--) begin axw(8'h10, input_words[sent]); sent++; end
            do begin axr(8'h20, level); if (level != 0) axr(8'h1c, value); end while (level != 0);
            axr(8'h04, status);
            if (retired < last && (status[0] || status[7])) $fatal(1, "stopped after %0d retirements, status %08h", retired, status);
        end
        $display("V2_DONE");
        $finish;
    end
    initial begin #40s; $fatal(1, "watchdog expired"); end
endmodule
