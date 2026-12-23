`timescale 1ns/1ps
// LAB04 shell (docs/adr/0057-lab04-own-cores-and-board.md): one baseline core with its memories behind an AXI4-Lite slave,
// the same source in simulation and on the PYNQ-Z2. The host loads 16 KiB of code and 16 KiB of data, starts the core and
// reads back every word that the core wrote to its status register (0x2000_0000), each with the clock cycle of the write
// since reset. These are the PORT events of the LAB04 simulations, so both can be compared event by event.
//
// One define chooses the core:
//   CORE_SOC   the 1.0 SoC, compiled from final/design/rtl (B0, B1, B2) or from v2/rtl/v1_zmmul_p (B3)
//   CORE_PICO  PicoRV32 (B4)          CORE_CV32  CV32E40P with Xpulp (B5)
// B4 and B5 get memories that answer after one cycle, as in the testbenches tb_picorv32.v and tb_cv32e40p.sv.
//
// Registers (byte offsets). The bus never waits: a write that cannot be taken sets a sticky error bit.
//   00 CTRL        RW  bit 0 run. 0: core in reset, clears BOOT_COUNT, BOOT_CRC and the boot error. 0 -> 1: clears the counters
//   04 STAT        R   0 run, 1 done, 2 halted or trap, 3 boot error, 4 trace overflow, 15:8 halt cause (SoC)
//   08 BOOT_ADDR   RW  0C BOOT_DATA W  stores one word while the core is in reset and adds 4 to BOOT_ADDR
//   10 BOOT_COUNT  R   14 BOOT_CRC  R  number and CRC-32 (zlib) of the stored words
//   18 LAST        RW  the run is done when the core writes 1 after it wrote this word
//   1C BSS_END     RW  20 STACK_LOW R  lowest data write at or above BSS_END
//   24 TRACE_COUNT R   28 TRACE_INDEX RW   2C TRACE_CYCLE R   30 TRACE_WORD R (adds 1 to TRACE_INDEX)   34 TRACE_CRC R
//   38 CYCLE_LO    R   3C CYCLE_HI  R  (latched by the read of CYCLE_LO); counts from reset until done
//   40 BAD_ACCESS  R   44 ID R         48 TAG R  which build this is

module lab04_ram (                                            // 4096 words, byte writes, the old word on a read during a write
    input  logic clk, en, input logic [3:0] we, input logic [11:0] addr, input logic [31:0] din, output logic [31:0] dout
);
    (* ram_style = "block" *) logic [31:0] mem [0:4095];
    always_ff @(posedge clk) if (en) begin
        for (int b = 0; b < 4; b++) if (we[b]) mem[addr][8 * b +: 8] <= din[8 * b +: 8];
        dout <= mem[addr];
    end
endmodule

module lab04_shell #(parameter logic [31:0] TAG = 32'h0) (
    input  logic clk, resetn,
    input  logic [7:0] s_axi_awaddr, input logic s_axi_awvalid, output logic s_axi_awready,
    input  logic [31:0] s_axi_wdata, input logic s_axi_wvalid, output logic s_axi_wready,
    output logic s_axi_bvalid, input logic s_axi_bready,
    input  logic [7:0] s_axi_araddr, input logic s_axi_arvalid, output logic s_axi_arready,
    output logic [31:0] s_axi_rdata, output logic s_axi_rvalid, input logic s_axi_rready,
    output logic mon_valid, mon_done, output logic [31:0] mon_cycle, mon_word                 // for the simulation only
);
    localparam logic [31:0] ID = 32'h4C34_0001, PORT = 32'h2000_0000, RAM_END = 32'h1000_4000;
    localparam int DEPTH = 2048;

    logic run, done, armed, overflow, boot_valid, boot_ready, boot_error, halted;
    logic [7:0] cause;
    logic [31:0] boot_addr, boot_word, boot_count, boot_crc, last, bss_end, low, bad, trace_crc, cycle_hi;
    logic [63:0] cycles, trace_q;
    logic [11:0] count;
    logic [10:0] index;
    wire core_rst = !resetn || !run;

    // The core: every accepted data write, the end of the program, and accesses outside the memory map.
    logic ev_write, ev_bad;
    logic [31:0] ev_addr, ev_data;

`ifdef CORE_SOC
    fault_v_pkg::halt_cause_t halt_cause;
    fault_v_soc #(.IMEM_DELAY(1), .DMEM_DELAY(1), .UART_CLKS_PER_BIT(8)) u_soc (
        .clk(clk), .rst(core_rst), .boot_valid(boot_valid), .boot_addr(boot_addr), .boot_wdata(boot_word), .boot_wstrb(4'hf),
        .boot_ready(boot_ready), .gpio_in(2'b0), .gpio_out(), .uart_tx(), .program_status(), .halted(halted),
        .halt_cause(halt_cause), .fault_pc(), .fault_addr(), .pc(), .state(), .retire_valid(), .retire_rd_we(), .retire_pc(),
        .retire_instruction(), .retire_rd_data(), .retire_rd_addr());
    assign cause = 8'(halt_cause);
    assign ev_write = !core_rst && u_soc.ram_req_valid && u_soc.ram_req_ready && u_soc.b_req_write;
    assign ev_addr = u_soc.b_req_addr;
    assign ev_data = u_soc.b_req_wdata;
    assign ev_bad = 1'b0;                                     // the SoC answers a bad access with an error, which halts the core
`else
    wire boot_i = boot_valid && boot_addr[31:14] == 18'h0, boot_d = boot_valid && boot_addr[31:14] == 18'h4000;
    assign boot_ready = core_rst && (boot_i || boot_d);
    assign cause = 8'h0;
`endif

`ifdef CORE_PICO
    logic mem_valid, mem_ready, hit_i, hit_d;
    logic [31:0] mem_addr, mem_wdata, imem_q, dmem_q;
    logic [3:0] mem_wstrb;
    wire fire = !core_rst && mem_valid && !mem_ready;
    wire in_i = mem_addr[31:14] == 18'h0, in_d = mem_addr[31:14] == 18'h4000;
    picorv32 #(.ENABLE_FAST_MUL(1), .ENABLE_DIV(1), .BARREL_SHIFTER(1), .ENABLE_REGS_DUALPORT(1), .COMPRESSED_ISA(0),
               .PROGADDR_RESET(32'h0), .ENABLE_COUNTERS(1)) u_core (
        .clk(clk), .resetn(!core_rst), .trap(halted), .mem_valid(mem_valid), .mem_instr(), .mem_ready(mem_ready),
        .mem_addr(mem_addr), .mem_wdata(mem_wdata), .mem_wstrb(mem_wstrb), .mem_rdata(hit_i ? imem_q : hit_d ? dmem_q : 32'h0),
        .mem_la_read(), .mem_la_write(), .mem_la_addr(), .mem_la_wdata(), .mem_la_wstrb(),
        .pcpi_valid(), .pcpi_insn(), .pcpi_rs1(), .pcpi_rs2(), .pcpi_wr(1'b0), .pcpi_rd(32'b0), .pcpi_wait(1'b0),
        .pcpi_ready(1'b0), .irq(32'b0), .eoi(), .trace_valid(), .trace_data());
    always_ff @(posedge clk) begin
        mem_ready <= fire;
        if (fire) begin hit_i <= in_i; hit_d <= in_d; end
    end
    lab04_ram u_imem (.clk(clk), .en(boot_i || (fire && in_i)), .we({4{boot_i}}),
                      .addr(core_rst ? boot_addr[13:2] : mem_addr[13:2]), .din(boot_word), .dout(imem_q));
    lab04_ram u_dmem (.clk(clk), .en(boot_d || (fire && in_d)), .we(core_rst ? {4{boot_d}} : mem_wstrb),
                      .addr(core_rst ? boot_addr[13:2] : mem_addr[13:2]), .din(core_rst ? boot_word : mem_wdata), .dout(dmem_q));
    assign ev_write = fire && |mem_wstrb;
    assign ev_addr = mem_addr;
    assign ev_data = mem_wdata;
    assign ev_bad = fire && (in_i ? |mem_wstrb : !in_d && mem_addr != PORT);
`endif

`ifdef CORE_CV32
    logic instr_req, instr_valid, instr_hit, data_req, data_we, data_valid, hit_i, hit_d;
    logic [31:0] instr_addr, instr_q, data_addr, data_wdata, imem_q, dmem_q;
    logic [3:0] data_be;
    wire in_i = data_addr[31:14] == 18'h0, in_d = data_addr[31:14] == 18'h4000, instr_in = instr_addr[31:14] == 18'h0;
    wire fire = !core_rst && data_req;
    cv32e40p_top #(.COREV_PULP(1), .COREV_CLUSTER(0), .FPU(0), .ZFINX(0), .NUM_MHPMCOUNTERS(1)) u_core (
        .clk_i(clk), .rst_ni(!core_rst), .pulp_clock_en_i(1'b0), .scan_cg_en_i(1'b0),
        .boot_addr_i(32'h0), .mtvec_addr_i(32'h0), .dm_halt_addr_i(32'h0), .hart_id_i(32'h0), .dm_exception_addr_i(32'h0),
        .instr_req_o(instr_req), .instr_gnt_i(instr_req), .instr_rvalid_i(instr_valid), .instr_addr_o(instr_addr),
        .instr_rdata_i(instr_hit ? instr_q : 32'h0),
        .data_req_o(data_req), .data_gnt_i(data_req), .data_rvalid_i(data_valid), .data_we_o(data_we), .data_be_o(data_be),
        .data_addr_o(data_addr), .data_wdata_o(data_wdata), .data_rdata_i(hit_i ? imem_q : hit_d ? dmem_q : 32'h0),
        .irq_i(32'h0), .irq_ack_o(), .irq_id_o(), .debug_req_i(1'b0), .debug_havereset_o(), .debug_running_o(),
        .debug_halted_o(), .fetch_enable_i(1'b1), .core_sleep_o());
    always_ff @(posedge clk) begin
        instr_valid <= !core_rst && instr_req;
        data_valid <= fire;
        if (instr_req) instr_hit <= instr_in;
        if (fire) begin hit_i <= in_i; hit_d <= in_d; end
    end
    lab04_ram u_imem (.clk(clk), .en(boot_i || (!core_rst && instr_req && instr_in)), .we({4{boot_i}}),
                      .addr(core_rst ? boot_addr[13:2] : instr_addr[13:2]), .din(boot_word), .dout(instr_q));
    lab04_ram u_dmem (.clk(clk), .en(boot_d || (fire && in_d)), .we(core_rst ? {4{boot_d}} : data_be & {4{data_we}}),
                      .addr(core_rst ? boot_addr[13:2] : data_addr[13:2]), .din(core_rst ? boot_word : data_wdata), .dout(dmem_q));
    lab04_ram u_imem_copy (.clk(clk), .en(boot_i || (fire && in_i)), .we({4{boot_i}}),                // data reads of the code
                      .addr(core_rst ? boot_addr[13:2] : data_addr[13:2]), .din(boot_word), .dout(imem_q));
    assign halted = 1'b0;                                     // this core has no halt output
    assign ev_write = fire && data_we;
    assign ev_addr = data_addr;
    assign ev_data = data_wdata;
    assign ev_bad = (!core_rst && instr_req && !instr_in) || (fire && (in_i ? data_we : !in_d && data_addr != PORT));
`endif

    // The recorder
    (* ram_style = "block" *) logic [63:0] trace [0:DEPTH-1];
    wire port = ev_write && ev_addr == PORT && !done;
    wire keep = port && !count[11];
    assign mon_valid = port;
    assign mon_cycle = cycles[31:0];
    assign mon_word = ev_data;
    assign mon_done = done;
    always_ff @(posedge clk) begin
        if (keep) trace[count[10:0]] <= {cycles[31:0], ev_data};
        trace_q <= trace[index];
    end

    function automatic logic [31:0] crc32(input logic [31:0] value, input logic [31:0] word);                    // zlib, low byte first
        crc32 = value;
        for (int i = 0; i < 32; i++) crc32 = (crc32 >> 1) ^ ((crc32[0] ^ word[i]) ? 32'hEDB8_8320 : 32'h0);
    endfunction

    // The bus
    wire write = s_axi_awvalid && s_axi_wvalid && !s_axi_bvalid, read = s_axi_arvalid && !s_axi_rvalid;
    assign s_axi_awready = write;
    assign s_axi_wready = write;
    assign s_axi_arready = read;

    always_ff @(posedge clk) begin
        if (!resetn) begin
            {run, done, armed, overflow, boot_valid, boot_error, s_axi_bvalid, s_axi_rvalid} <= '0;
            {boot_addr, boot_word, boot_count, last, bss_end, bad, cycle_hi, s_axi_rdata} <= '0;
            {boot_crc, trace_crc} <= '1;
            {cycles, count, index} <= '0;
            low <= RAM_END;
        end else begin
            if (s_axi_bvalid && s_axi_bready) s_axi_bvalid <= 0;
            if (s_axi_rvalid && s_axi_rready) s_axi_rvalid <= 0;
            if (boot_valid) begin                             // one cycle: both kinds of memory take the word at once
                boot_valid <= 0;
                if (!boot_ready) boot_error <= 1;
                else begin
                    boot_addr <= boot_addr + 4;
                    boot_count <= boot_count + 1;
                    boot_crc <= crc32(boot_crc, boot_word);
                end
            end
            if (run && !done) cycles <= cycles + 1;
            if (run && !done && ev_bad) bad <= bad + 1;
            if (ev_write && !done && ev_addr >= bss_end && ev_addr < RAM_END && ev_addr < low) low <= ev_addr;
            if (port) begin
                if (keep) begin
                    count <= count + 1;
                    trace_crc <= crc32(crc32(trace_crc, ev_data), cycles[31:0]);
                end else overflow <= 1;
                if (ev_data == last) armed <= 1;
                if (armed && ev_data == 32'h1) done <= 1;
            end
            if (write) begin
                s_axi_bvalid <= 1;
                case (s_axi_awaddr[7:2])
                    6'h00: begin
                        run <= s_axi_wdata[0];
                        if (!s_axi_wdata[0]) begin boot_count <= '0; boot_crc <= '1; boot_error <= 0; end
                        else if (!run) begin
                            {done, armed, overflow} <= '0;
                            {cycles, count, bad} <= '0;
                            trace_crc <= '1;
                            low <= RAM_END;
                        end
                    end
                    6'h02: boot_addr <= s_axi_wdata;
                    6'h03: if (run || boot_valid) boot_error <= 1; else begin boot_word <= s_axi_wdata; boot_valid <= 1; end
                    6'h06: last <= s_axi_wdata;
                    6'h07: bss_end <= s_axi_wdata;
                    6'h0A: index <= s_axi_wdata[10:0];
                    default: ;
                endcase
            end
            if (read) begin
                s_axi_rvalid <= 1;
                case (s_axi_araddr[7:2])
                    6'h00: s_axi_rdata <= {31'h0, run};
                    6'h01: s_axi_rdata <= {16'h0, cause, 3'h0, overflow, boot_error, halted, done, run};
                    6'h02: s_axi_rdata <= boot_addr;
                    6'h04: s_axi_rdata <= boot_count;
                    6'h05: s_axi_rdata <= ~boot_crc;
                    6'h06: s_axi_rdata <= last;
                    6'h07: s_axi_rdata <= bss_end;
                    6'h08: s_axi_rdata <= low;
                    6'h09: s_axi_rdata <= 32'(count);
                    6'h0A: s_axi_rdata <= 32'(index);
                    6'h0B: s_axi_rdata <= trace_q[63:32];
                    6'h0C: begin s_axi_rdata <= trace_q[31:0]; index <= index + 1; end
                    6'h0D: s_axi_rdata <= ~trace_crc;
                    6'h0E: begin s_axi_rdata <= cycles[31:0]; cycle_hi <= cycles[63:32]; end
                    6'h0F: s_axi_rdata <= cycle_hi;
                    6'h10: s_axi_rdata <= bad;
                    6'h11: s_axi_rdata <= ID;
                    6'h12: s_axi_rdata <= TAG;
                    default: s_axi_rdata <= '0;
                endcase
            end
        end
    end
endmodule
