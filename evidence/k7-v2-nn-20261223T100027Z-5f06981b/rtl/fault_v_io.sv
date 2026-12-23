`timescale 1ns/1ps
// H2T-3 version of the 1.0 UART/GPIO block (replaces v1_zmmul_p/fault_v_io.sv in the H2T source list).
// Unchanged from H2: UART TX data 0x100 (W), status 0x104 (R) bits [1] tx_busy [0] tx_idle, GPIO out 0x200 (R/W),
// GPIO in 0x204 (R). Added (h2t_arch §6.3, §8):
//   0x104 bit 2 RX valid, bit 3 RX overrun.
//   0x108 R: received byte (0 when RX valid = 0), no side effect.  W (any value): pop, clears RX valid and overrun.
//         A byte that arrives while RX valid = 1 is dropped (the held byte is kept) and sets overrun, unless the pop
//         happens in the same cycle (then the new byte is held). A frame error delivers nothing and sets nothing.
//   0x208 R: GPIO change flags [1:0], set when the synchronized input differs from its value one cycle earlier.
//         W: write 1 to clear; a change in the same cycle keeps the bit set. No flag in the first 3 cycles after reset
//         (the synchronizer is still filling), so a pin that is already high at reset does not count as a change.
module fault_v_io #(parameter integer UART_CLKS_PER_BIT=217)(
    input logic clk,rst,req_valid,req_write,
    input logic [31:0] req_addr,req_wdata,
    input logic [3:0] req_wstrb,
    output logic req_ready,rsp_valid,rsp_err,
    output logic [31:0] rsp_data,
    input logic rsp_ready,
    input logic [1:0] gpio_in,
    output logic [3:0] gpio_out,
    output logic uart_tx,
    input logic uart_rx,
    output logic tx_idle,rx_valid,
    output logic [1:0] gpio_chg
);
    localparam logic [31:0] UART_DATA=32'h20000100,UART_STATUS=32'h20000104,UART_RX=32'h20000108;
    localparam logic [31:0] GPIO_OUT=32'h20000200,GPIO_IN=32'h20000204,GPIO_CHG=32'h20000208;
    logic tx_busy;
    wire legal_tx_write=(req_addr==UART_DATA)&&req_write&&(req_wstrb==4'hf);
    wire fire=req_valid && req_ready;
    assign req_ready=!rst && !rsp_valid && !(legal_tx_write && tx_busy);
    assign tx_idle=!tx_busy;
    uart_tx #(.CLKS_PER_BIT(UART_CLKS_PER_BIT)) u_tx(
        .clk(clk),.rst(rst),.start(fire && legal_tx_write),.data(req_wdata[7:0]),
        .tx(uart_tx),.busy(tx_busy));
    logic rx_new,rx_ferr,rx_ovr; logic [7:0] rx_data,rx_hold;
    fault_v_uart_rx #(.CLKS_PER_BIT(UART_CLKS_PER_BIT)) u_rx(.clk,.rst,.rx(uart_rx),.valid(rx_new),.frame_error(rx_ferr),.data(rx_data));
    wire full_word=req_wstrb==4'hf;
    wire pop=fire && req_write && full_word && req_addr==UART_RX;
    wire [1:0] chg_clr={2{fire && req_write && full_word && req_addr==GPIO_CHG}} & req_wdata[1:0];
    logic [1:0] g_meta,g_sync,g_prev,warm;   // warm: no change flag until the synchronizer holds real samples
    always_ff @(posedge clk) begin
        if (rst) begin
            gpio_out<=0;rsp_valid<=0;rsp_err<=0;rsp_data<=0;
            rx_valid<=0;rx_ovr<=0;rx_hold<=0;g_meta<=0;g_sync<=0;g_prev<=0;gpio_chg<=0;warm<=0;
        end else begin
            g_meta<=gpio_in; g_sync<=g_meta; g_prev<=g_sync;
            if (warm!=3) warm<=warm+1;
            gpio_chg<=(gpio_chg & ~chg_clr) | ((warm==3) ? (g_sync ^ g_prev) : 2'b0);
            if (pop) begin rx_valid<=0; rx_ovr<=0; end
            if (rx_new) begin
                if (rx_valid && !pop) rx_ovr<=1;
                else begin rx_hold<=rx_data; rx_valid<=1; end
            end
            if (rsp_valid && rsp_ready) rsp_valid<=0;
            if (fire) begin
                rsp_valid<=1;rsp_err<=0;rsp_data<=0;
                if (req_write && !full_word) rsp_err<=1;
                else case(req_addr)
                    UART_DATA: if (!req_write) rsp_err<=1;
                    UART_STATUS: if (req_write) rsp_err<=1;
                                 else rsp_data<={28'b0,rx_ovr,rx_valid,tx_busy,!tx_busy};
                    UART_RX: if (!req_write) rsp_data<={24'b0,rx_valid ? rx_hold : 8'b0};
                    GPIO_OUT: begin
                        rsp_data<={28'b0,gpio_out};
                        if(req_write) gpio_out<=req_wdata[3:0];
                    end
                    GPIO_IN: if(req_write) rsp_err<=1;
                             else rsp_data<={30'b0,gpio_in};
                    GPIO_CHG: if (!req_write) rsp_data<={30'b0,gpio_chg};
                    default:rsp_err<=1;
                endcase
            end
        end
    end
endmodule
