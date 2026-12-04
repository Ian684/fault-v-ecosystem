`timescale 1ns/1ps
// Run a firmware image on the UNMODIFIED Fault-V 1.0 SoC RTL (final/design/rtl) with the sky130 SRAM models.
// Loads IMEM/DMEM through the real boot port, timestamps every write to the status MMIO (firmware writes w+2 at the
// end of window w), and dumps g_out[] after the CPU halts. Args file fw_args.txt: <imem.hex> <dmem.hex> <nwin> <g_out word idx> <imem words>
module tb_fw;
    import fault_v_pkg::*;
    logic clk = 0; always #5 clk = ~clk;
    logic rst = 1, boot_valid = 0; logic [31:0] boot_addr = 0, boot_wdata = 0; wire boot_ready;
    wire halted; wire [31:0] program_status; halt_cause_t halt_cause;
    logic [31:0] fault_pc, fault_addr;
    fault_v_soc #(.IMEM_DELAY(1), .DMEM_DELAY(1), .UART_CLKS_PER_BIT(8)) dut(
        .clk(clk), .rst(rst), .boot_valid(boot_valid), .boot_addr(boot_addr), .boot_wdata(boot_wdata), .boot_wstrb(4'hf),
        .boot_ready(boot_ready), .gpio_in(2'b0), .gpio_out(), .uart_tx(), .program_status(program_status), .halted(halted),
        .halt_cause(halt_cause), .fault_pc(fault_pc), .fault_addr(fault_addr), .pc(), .state(), .retire_valid(),
        .retire_rd_we(), .retire_pc(), .retire_instruction(), .retire_rd_data(), .retire_rd_addr());
    logic [31:0] imem [0:4095], dmem [0:4095];
    string fi, fd; integer nwin, gout, nimem;
    longint cycle = 0, last_ts = 0; integer retired = 0;
    always @(posedge clk) if (!rst) begin cycle <= cycle + 1; if (dut.retire_valid) retired <= retired + 1; end
    logic [31:0] prev_status = 0;
    always @(posedge clk) if (!rst && program_status !== prev_status) begin
        prev_status <= program_status;
        if (program_status >= 2) begin
            $display("WIN %0d cycles=%0d at=%0d retired=%0d", program_status - 2, cycle - last_ts, cycle, retired);
            last_ts <= cycle;
        end
    end
    function automatic logic [31:0] peek(input integer index);
        case (index / 512)
            0: return dut.u_dmem.banks[0].u_sram.mem[index % 512]; 1: return dut.u_dmem.banks[1].u_sram.mem[index % 512];
            2: return dut.u_dmem.banks[2].u_sram.mem[index % 512]; 3: return dut.u_dmem.banks[3].u_sram.mem[index % 512];
            4: return dut.u_dmem.banks[4].u_sram.mem[index % 512]; 5: return dut.u_dmem.banks[5].u_sram.mem[index % 512];
            6: return dut.u_dmem.banks[6].u_sram.mem[index % 512]; 7: return dut.u_dmem.banks[7].u_sram.mem[index % 512];
            default: return 32'bx;
        endcase
    endfunction
    initial begin
        begin : args  // Vivado's .bat wrappers split on '=', so arguments come from fw_args.txt in the run dir
            integer af, n;
            af = $fopen("fw_args.txt", "r");
            if (af == 0) $fatal(1, "fw_args.txt missing");
            n = $fscanf(af, "%s %s %d %d %d", fi, fd, nwin, gout, nimem);
            if (n != 5) $fatal(1, "fw_args.txt format");
            $fclose(af);
        end
        for (int k = 0; k < 4096; k++) begin imem[k] = 32'h00100073; dmem[k] = 0; end  // unused IMEM = EBREAK
        $readmemh(fi, imem); $readmemh(fd, dmem);
        @(negedge clk); boot_valid = 1;
        for (int k = 0; k < nimem + 4096; k++) begin
            if (k < nimem) begin boot_addr = k * 4; boot_wdata = imem[k]; end
            else begin boot_addr = 32'h10000000 + (k - nimem) * 4; boot_wdata = dmem[k - nimem]; end
            @(posedge clk); if (!boot_ready) $fatal(1, "boot port not ready"); @(negedge clk);
        end
        boot_valid = 0; repeat (3) @(posedge clk); @(negedge clk); rst = 0;
        fork
            begin wait (halted); end
            begin repeat (130000000) @(posedge clk); $display("TIMEOUT"); end
        join_any
        #1;
        $display("HALT cause=%0d status=%0d cycles=%0d retired=%0d fault_pc=%h fault_addr=%h", halt_cause, program_status,
                 cycle, retired, fault_pc, fault_addr);
        for (int w = 0; w < nwin; w++) $display("OUT %0d %0d", w, $signed(peek(gout + w)));
        $display("DONE");
        $finish;
    end
endmodule
