`timescale 1ns/1ps
// FPGA stand-in for sky130_sram_2kbyte_1rw1r_32x512_8 (G7 DSE synthesis; ASIC builds keep the real macro).
// Same module name and ports, so fault_v_soc synthesizes unchanged. Cycle behaviour as used by the SoC:
//   port 0: csb0=0, web0=0 -> byte-masked write; csb0=0, web0=1 -> read, data on dout0 after the clock edge
//           (registered output, held until the next read);
//   port 1: csb1=0 -> read, data on dout1 after the clock edge.
// Infers one RAMB18/RAMB36 simple-dual-port block (true dual port when Vivado chooses) per instance.
// Differences from the behavioural macro model: no X between reads (dout holds), and a same-address port-0 write /
// port-1 read in one cycle returns the old word (the SoC never does this: the engine writes and reads its rings at
// different frames, Invariant I).
module sky130_sram_2kbyte_1rw1r_32x512_8 (
    input  logic        clk0, csb0, web0,
    input  logic [3:0]  wmask0,
    input  logic [8:0]  addr0,
    input  logic [31:0] din0,
    output logic [31:0] dout0,
    input  logic        clk1, csb1,
    input  logic [8:0]  addr1,
    output logic [31:0] dout1
);
    (* ram_style = "block" *) logic [31:0] mem [0:511];
    always_ff @(posedge clk0) begin
        if (!csb0 && !web0)
            for (int b = 0; b < 4; b++) if (wmask0[b]) mem[addr0][8 * b +: 8] <= din0[8 * b +: 8];
        if (!csb0 && web0) dout0 <= mem[addr0];
    end
    always_ff @(posedge clk1) if (!csb1) dout1 <= mem[addr1];
endmodule
