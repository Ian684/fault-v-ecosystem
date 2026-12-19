`timescale 1ns/1ps
// Fault-V 2.0 G7 SoC (ADR-0022): the 1.0 SoC (pipelined Zmmul core rtl/v1_zmmul_p, 1.0 DMA/accelerator/IO kept) with
//   - fv2_mem: the same DMEM/scratchpad macros, engine on port 0/1 (port 1 was unused in 1.0);
//   - fv2_seq (streaming state + fused-output engine, P/CERT_EN parameters) as a memory master and MMIO slave;
//   - fv2_stream_io (sensor FIFO in, results out).
// The module keeps the 1.0 name, ports and internal instance names (u_cpu, u_dma, u_acc, u_dmem/u_scratch.banks[k].u_sram,
// arb_owner, b_req_addr...) so the frozen 1.0 testbenches run unchanged; the new stream inputs default to idle.
module fault_v_soc #(
    parameter string IMEM_FILE="",
    parameter integer IMEM_DELAY=1,
    parameter integer DMEM_DELAY=1,
    parameter integer UART_CLKS_PER_BIT=217,
    parameter int SEQ_P=1,
    parameter bit SEQ_CERT=0,
    parameter int SEQ_W=16,
    parameter int SEQ_QD=8,
    parameter int SEQ_CSCHEME=0,
    parameter bit CPU_REQ_REG=0,     // G8: 1 = one-entry register slice on the CPU data request (cuts CPU decode and the region-lock compare ->
                                     // arbiter -> bank write enable; +1 cycle per CPU data access; ADR-0023)
    parameter bit CPU_REQ_DEC=0      // G8: 1 (needs CPU_REQ_REG) = the CPU target decode (io/seq/sio/dma/acc hits) is also computed when the
                                     // request enters the slice; exact, the hits are functions of the registered address only (ADR-0023)
) (
    input logic clk,rst,
    input logic boot_valid,
    input logic [31:0] boot_addr,boot_wdata,
    input logic [3:0] boot_wstrb,
    output logic boot_ready,
    input logic [1:0] gpio_in,
    output logic [3:0] gpio_out,
    output logic uart_tx,
    input  logic uart_rx,     // H2T-3 UART RX (idle high); the H2 ASIC top shares this pin with its boot loader
    output logic [31:0] program_status,
    output logic halted,
    output fault_v_pkg::halt_cause_t halt_cause,
    output logic [31:0] fault_pc,fault_addr,pc,
    output fault_v_pkg::cpu_state_t state,
    output logic retire_valid,retire_rd_we,
    output logic [31:0] retire_pc,retire_instruction,retire_rd_data,
    output logic [4:0] retire_rd_addr,
    // streaming I/O
    input  logic sin_valid,
    input  logic [31:0] sin_data,
    output logic sin_ready,
    output logic sout_valid,
    output logic [31:0] sout_data,
    output logic trap_seen,
    output logic [31:0] trap_cause,
    output logic seq_busy
);
    import fault_v_stream_pkg::*;
    wire [1:0] boot_select=boot_addr<32'h00004000 ? 0:
      (boot_addr>=32'h10000000 && boot_addr<32'h10004000)?1:
      (boot_addr>=32'h10010000 && boot_addr<32'h10011000)?2:3;
    wire [2:0] memory_boot_ready;
    assign boot_ready=boot_select==3?1'b0:memory_boot_ready[boot_select];

    logic imem_req_valid,imem_req_ready,imem_rsp_valid,imem_rsp_err,imem_rsp_ready;
    logic [31:0] imem_req_addr,imem_rsp_data;
    logic dmem_req_valid,dmem_req_ready,dmem_req_write,dmem_rsp_valid,dmem_rsp_err,dmem_rsp_ready;
    logic [31:0] dmem_req_addr,dmem_req_wdata,dmem_rsp_data;
    logic [3:0] dmem_req_wstrb;
    logic [31:0] unused_status,scratch_unused_status;
    logic bus_pending,selected_scratch,lock_rsp_valid;
    logic [3:0] selected_target,request_target;
    wire selected_io=selected_target==1;
    logic ram_req_ready,ram_rsp_valid,ram_rsp_err,ram_rsp_ready;
    logic io_req_ready,io_rsp_valid,io_rsp_err,io_rsp_ready;
    logic [31:0] ram_rsp_data,io_rsp_data;
    logic sp_req_ready,sp_rsp_valid,sp_rsp_err,sp_rsp_ready;
    logic [31:0] sp_rsp_data;
    logic dma_cfg_ready,dma_cfg_valid,dma_cfg_err,dma_cfg_rsp_ready;
    logic acc_cfg_ready,acc_cfg_valid,acc_cfg_err,acc_cfg_rsp_ready;
    logic [31:0] dma_cfg_data,acc_cfg_data;
    logic dma_busy,acc_busy;
    logic [31:0] dma_a,dma_b,dma_dst,dma_count,acc_a,acc_b,acc_dst,acc_count;
    logic [2:0] m_req_valid,m_req_write,m_req_ready,m_rsp_valid,m_rsp_err,m_rsp_ready;
    logic [2:0][31:0] m_req_addr,m_req_wdata,m_rsp_data;
    logic [2:0][3:0] m_req_wstrb;
    logic b_req_valid,b_req_write,b_req_ready,b_rsp_valid,b_rsp_ready,b_rsp_err,arb_pending;
    logic [31:0] b_req_addr,b_req_wdata,b_rsp_data;
    logic [3:0] b_req_wstrb;
    logic [1:0] arb_owner;
    function automatic logic [4:0] cpu_hits(input logic [31:0] a); // {acc,dma,sio,seq,io}
        return {a[31:5]==27'h1000020, a[31:5]==27'h1000018, a[31:4]==28'h2000200, a[31:12]==20'h20001,
                (a[31:4]==28'h2000010) || (a[31:4]==28'h2000020)};
    endfunction
    logic [4:0] hits_q;
    wire [4:0] hits=(CPU_REQ_REG && CPU_REQ_DEC) ? hits_q : cpu_hits(dmem_req_addr);
    wire io_hit=hits[0];
    wire seq_hit=hits[1];
    wire sio_hit=hits[2];
    logic seq_req_ready,seq_rsp_valid,seq_rsp_err,sio_req_ready,sio_rsp_valid,sio_rsp_err;
    logic [31:0] seq_rsp_data,sio_rsp_data;
    wire dma_hit=hits[3];
    wire acc_hit=hits[4];
    // 1.0 region lock: a CPU data access inside a busy DMA/accelerator job's regions gets an error response.
    // With CPU_REQ_REG the region-membership part is computed when the request enters the slice (lk_*_q) and only
    // the live busy bits are applied each cycle. Exact: the job registers (dma_a/dst/count, acc_a/b/dst/count) are
    // written only by CPU config writes, which are themselves the CPU's single outstanding request, so they cannot
    // change while a request waits in the slice (ADR-0023).
    logic lk_dma_q,lk_acc_q;
    function automatic logic lk_dma(input logic [31:0] a);
        return in_region(a,dma_a,dma_count<<2) || in_region(a,dma_dst,dma_count<<2);
    endfunction
    function automatic logic lk_acc(input logic [31:0] a);
        return in_region(a,acc_a,acc_count<<2) || in_region(a,acc_b,acc_count<<2) || in_region(a,acc_dst,4);
    endfunction
    wire cpu_locked=CPU_REQ_REG ? ((dma_busy && lk_dma_q) || (acc_busy && lk_acc_q)) :
                    ((dma_busy && lk_dma(dmem_req_addr)) || (acc_busy && lk_acc(dmem_req_addr)));
    wire scratch_hit=b_req_addr>=SCRATCH_BASE && b_req_addr<SCRATCH_END;
    wire ram_req_valid=b_req_valid && !scratch_hit;
    wire sp_req_valid=b_req_valid && scratch_hit;
    function automatic logic clint_hit(input logic [31:0] a);
        return a[31:16]==16'h0200 && a[15:0] inside {16'h0000,16'h4000,16'h4004,16'hbff8,16'hbffc};
    endfunction
    // H2T-3 PLIC (h2t_arch ¡±6.2): word registers only; any other address in the window is not a PLIC hit and gets
    // the unmapped error like any unmapped address.
    function automatic logic plic_hit(input logic [31:0] a);
        return a[31:22]==10'h030 && a[1:0]==0 && ((a[21:6]==0 && a[5:2]<=8) ||
               a[21:0] inside {22'h001000,22'h002000,22'h200000,22'h200004});
    endfunction
    logic msip,mtip,meip;
    // Include interrupt controllers in the existing request decode slice.
    logic [1:0] irq_hits_q;
    wire [1:0] irq_hits = CPU_REQ_REG && CPU_REQ_DEC ? irq_hits_q :
                           {plic_hit(dmem_req_addr),clint_hit(dmem_req_addr)};
    logic [31:0] plic_data;
    logic [63:0] mtime;
    logic [31:0] clint_data;
    h2t_clint u_clint(.clk,.rst,.msip,.mtip,.mtime,.rdata(clint_data),
        .fire(dmem_req_valid && dmem_req_ready && request_target==7),
        .wr(dmem_req_write),.off(dmem_req_addr[15:0]),.data(dmem_req_wdata));

    wire io_req_valid=dmem_req_valid && !bus_pending && request_target==1;
    wire dma_cfg_req_valid=dmem_req_valid && !bus_pending && request_target==2;
    wire acc_cfg_req_valid=dmem_req_valid && !bus_pending && request_target==3;
    always_comb begin
        request_target=0;
        if(io_hit)request_target=1;
        else if(seq_hit)request_target=5;
        else if(sio_hit)request_target=6;
        else if(dma_hit)request_target=2;
        else if(acc_hit)request_target=3;
        else if(irq_hits[0])request_target=7;
        else if(irq_hits[1])request_target=8;
        else if(cpu_locked)request_target=4;
        dmem_req_ready=0;dmem_rsp_valid=0;dmem_rsp_err=0;dmem_rsp_data=0;
        if(!rst && !bus_pending)case(request_target)
            0:dmem_req_ready=m_req_ready[0];
            1:dmem_req_ready=io_req_ready;
            2:dmem_req_ready=dma_cfg_ready;
            3:dmem_req_ready=acc_cfg_ready;
            4:dmem_req_ready=!lock_rsp_valid;
            5:dmem_req_ready=seq_req_ready;
            6:dmem_req_ready=sio_req_ready;
            7:dmem_req_ready=1;
            8:dmem_req_ready=1;
            default:begin end
        endcase
        if(!rst && bus_pending)case(selected_target)
            0:begin dmem_rsp_valid=m_rsp_valid[0];dmem_rsp_err=m_rsp_err[0];dmem_rsp_data=m_rsp_data[0];end
            1:begin dmem_rsp_valid=io_rsp_valid;dmem_rsp_err=io_rsp_err;dmem_rsp_data=io_rsp_data;end
            2:begin dmem_rsp_valid=dma_cfg_valid;dmem_rsp_err=dma_cfg_err;dmem_rsp_data=dma_cfg_data;end
            3:begin dmem_rsp_valid=acc_cfg_valid;dmem_rsp_err=acc_cfg_err;dmem_rsp_data=acc_cfg_data;end
            4:begin dmem_rsp_valid=lock_rsp_valid;dmem_rsp_err=1;end
            5:begin dmem_rsp_valid=seq_rsp_valid;dmem_rsp_err=seq_rsp_err;dmem_rsp_data=seq_rsp_data;end
            7:begin dmem_rsp_valid=1;dmem_rsp_data=clint_data;end
            8:begin dmem_rsp_valid=1;dmem_rsp_data=plic_data;end
            6:begin dmem_rsp_valid=sio_rsp_valid;dmem_rsp_err=sio_rsp_err;dmem_rsp_data=sio_rsp_data;end
            default:begin end
        endcase
    end
    // Target zero is the complement of all device hits and live locks.
    // Avoid encoding and then decoding the priority mux before arbitration.
    assign m_req_valid[0]=!rst && dmem_req_valid && !bus_pending &&
                         !(|hits) && !(|irq_hits) && !cpu_locked;
    assign m_req_write[0]=dmem_req_write;assign m_req_addr[0]=dmem_req_addr;
    assign m_req_wdata[0]=dmem_req_wdata;assign m_req_wstrb[0]=dmem_req_wstrb;
    assign m_rsp_ready[0]=!rst && bus_pending && selected_target==0 && dmem_rsp_ready;
    assign io_rsp_ready=!rst && bus_pending && selected_target==1 && dmem_rsp_ready;
    assign dma_cfg_rsp_ready=!rst && bus_pending && selected_target==2 && dmem_rsp_ready;
    assign acc_cfg_rsp_ready=!rst && bus_pending && selected_target==3 && dmem_rsp_ready;
    assign b_req_ready=scratch_hit?sp_req_ready:ram_req_ready;
    assign b_rsp_valid=selected_scratch?sp_rsp_valid:ram_rsp_valid;
    assign b_rsp_err=selected_scratch?sp_rsp_err:ram_rsp_err;
    assign b_rsp_data=selected_scratch?sp_rsp_data:ram_rsp_data;
    assign sp_rsp_ready=b_rsp_ready && selected_scratch;
    assign ram_rsp_ready=b_rsp_ready && !selected_scratch;
    always_ff @(posedge clk)begin
        if(rst)begin bus_pending<=0;selected_target<=0;selected_scratch<=0;lock_rsp_valid<=0;end
        else begin
            if(dmem_req_valid && dmem_req_ready)begin
                bus_pending<=1;selected_target<=request_target;
                if(request_target==4)lock_rsp_valid<=1;
            end
            if(dmem_rsp_valid && dmem_rsp_ready)begin bus_pending<=0;if(selected_target==4)lock_rsp_valid<=0;end
            if(b_req_valid && b_req_ready)selected_scratch<=scratch_hit;
        end
    end
    fault_v_mem_arbiter u_arb(.clk(clk),.rst(rst),.m_req_valid(m_req_valid),.m_req_write(m_req_write),.m_req_addr(m_req_addr),
        .m_req_wdata(m_req_wdata),.m_req_wstrb(m_req_wstrb),.m_req_ready(m_req_ready),.m_rsp_valid(m_rsp_valid),.m_rsp_err(m_rsp_err),
        .m_rsp_data(m_rsp_data),.m_rsp_ready(m_rsp_ready),.req_valid(b_req_valid),.req_write(b_req_write),.req_addr(b_req_addr),
        .req_wdata(b_req_wdata),.req_wstrb(b_req_wstrb),.req_ready(b_req_ready),.rsp_valid(b_rsp_valid),.rsp_err(b_rsp_err),
        .rsp_data(b_rsp_data),.rsp_ready(b_rsp_ready),.pending(arb_pending),.owner(arb_owner));
    fault_v_dma u_dma(.clk(clk),.rst(rst),.cfg_req_valid(dma_cfg_req_valid),.cfg_req_write(dmem_req_write),
        .cfg_req_addr(dmem_req_addr),.cfg_req_wdata(dmem_req_wdata),.cfg_req_wstrb(dmem_req_wstrb),
        .cfg_req_ready(dma_cfg_ready),.cfg_rsp_valid(dma_cfg_valid),.cfg_rsp_err(dma_cfg_err),.cfg_rsp_data(dma_cfg_data),.cfg_rsp_ready(dma_cfg_rsp_ready),
        .mem_req_valid(m_req_valid[1]),.mem_req_write(m_req_write[1]),.mem_req_addr(m_req_addr[1]),.mem_req_wdata(m_req_wdata[1]),.mem_req_wstrb(m_req_wstrb[1]),
        .mem_req_ready(m_req_ready[1]),.mem_rsp_valid(m_rsp_valid[1]),.mem_rsp_err(m_rsp_err[1]),.mem_rsp_data(m_rsp_data[1]),.mem_rsp_ready(m_rsp_ready[1]),
        .acc_busy(acc_busy),.acc_a(acc_a),.acc_b(acc_b),.acc_dst(acc_dst),.acc_count(acc_count),.busy(dma_busy),.src_a(dma_a),.src_b(dma_b),.dst(dma_dst),.count(dma_count));
    fault_v_accelerator u_acc(.clk(clk),.rst(rst),.cfg_req_valid(acc_cfg_req_valid),.cfg_req_write(dmem_req_write),
        .cfg_req_addr(dmem_req_addr),.cfg_req_wdata(dmem_req_wdata),.cfg_req_wstrb(dmem_req_wstrb),
        .cfg_req_ready(acc_cfg_ready),.cfg_rsp_valid(acc_cfg_valid),.cfg_rsp_err(acc_cfg_err),.cfg_rsp_data(acc_cfg_data),.cfg_rsp_ready(acc_cfg_rsp_ready),
        .mem_req_valid(m_req_valid[2]),.mem_req_write(m_req_write[2]),.mem_req_addr(m_req_addr[2]),.mem_req_wdata(m_req_wdata[2]),.mem_req_wstrb(m_req_wstrb[2]),
        .mem_req_ready(m_req_ready[2]),.mem_rsp_valid(m_rsp_valid[2]),.mem_rsp_err(m_rsp_err[2]),.mem_rsp_data(m_rsp_data[2]),.mem_rsp_ready(m_rsp_ready[2]),
        .dma_busy(dma_busy),.dma_a(dma_a),.dma_dst(dma_dst),.dma_count(dma_count),.busy(acc_busy),.src_a(acc_a),.src_b(acc_b),.dst(acc_dst),.count(acc_count));
    // CPU data request, optionally through a one-entry register slice. The CPU has at most one data access
    // outstanding (it waits for the response), so the slice never needs a second entry: it accepts when empty,
    // presents the registered request downstream until accepted, and the response path is unchanged.
    logic c_req_valid,c_req_ready,c_req_write; logic [31:0] c_req_addr,c_req_wdata; logic [3:0] c_req_wstrb;
    if (CPU_REQ_REG) begin : g_cpu_req_reg
        logic full;
        always_ff @(posedge clk) begin
            if (rst) full<=0;
            else if (!full) begin
                if (c_req_valid) begin
                    full<=1; dmem_req_write<=c_req_write; dmem_req_addr<=c_req_addr;
                    dmem_req_wdata<=c_req_wdata; dmem_req_wstrb<=c_req_wstrb;
                    lk_dma_q<=lk_dma(c_req_addr); lk_acc_q<=lk_acc(c_req_addr); hits_q<=cpu_hits(c_req_addr);
                    irq_hits_q<={plic_hit(c_req_addr),clint_hit(c_req_addr)};
                end
            end else if (dmem_req_ready) full<=0;
        end
        assign dmem_req_valid=full;
        assign c_req_ready=!full;
    end else begin : g_cpu_req_direct
        assign dmem_req_valid=c_req_valid; assign dmem_req_write=c_req_write; assign dmem_req_addr=c_req_addr;
        assign dmem_req_wdata=c_req_wdata; assign dmem_req_wstrb=c_req_wstrb; assign c_req_ready=dmem_req_ready;
        assign lk_dma_q=1'b0; assign lk_acc_q=1'b0; assign hits_q=5'b0; assign irq_hits_q=0;
    end
    // Preflight the unsliced CPU address in ST_MEM_CHECK. No downstream
    // valid is asserted on rejection. The store aligner already drives strobes.
    wire store_op=|c_req_wstrb;
    wire [11:0] off=c_req_addr[11:0];
    wire [4:0] pre_hits=cpu_hits(c_req_addr);
    wire s_cmd_ready;
    logic reject_data;
    always_comb begin
        reject_data=1;
        if (clint_hit(c_req_addr)) reject_data=0;
        else if (plic_hit(c_req_addr)) reject_data=store_op && c_req_addr[21:0]==22'h001000;   // pending is read-only
        else if (pre_hits[1]) begin
            if (!store_op) reject_data=off<12'h800 || off>=12'hc00;
            else if (off<12'h400) reject_data=!s_cmd_ready;
            else reject_data=!(off inside {12'h400,12'h404,12'h410} ||
                               (SEQ_CERT && (off==12'h408 || off==12'h40c)));
        end else if (pre_hits[2])
            reject_data=store_op ? off!=8 : (off!=0 && off!=4);
        else if (pre_hits[3] || pre_hits[4])
            reject_data=store_op && ((pre_hits[3] ? dma_busy : acc_busy) ||
                (off[4:2]==0 ? c_req_wdata>2 : (off[4:2]<2 || off[4:2]>5)));
        else if (pre_hits[0]) case (off)
            12'h100: reject_data=!store_op;
            12'h104,12'h204: reject_data=store_op;
            12'h200,12'h108,12'h208: reject_data=0;   // 0x108 RX (R, W = pop), 0x208 GPIO change (R, W1C)
            default: reject_data=1;
        endcase
        else if (c_req_addr[31:14]==18'h04000 || c_req_addr[31:12]==20'h10010 ||
                 c_req_addr==32'h20000000)
            reject_data=(dma_busy && lk_dma(c_req_addr)) || (acc_busy && lk_acc(c_req_addr));
    end

    fault_v_cpu u_cpu(.*,.dmem_req_valid(c_req_valid),.dmem_req_ready(c_req_ready),.dmem_req_write(c_req_write),
        .dmem_req_addr(c_req_addr),.dmem_req_wdata(c_req_wdata),.dmem_req_wstrb(c_req_wstrb));
    fault_v_memory #(.BASE_ADDR(0),.READ_ONLY(1),.INIT_FILE(IMEM_FILE),.RESPONSE_DELAY(IMEM_DELAY)) u_imem(
        .clk(clk),.rst(rst),.req_valid(imem_req_valid),.req_ready(imem_req_ready),
        .req_write(1'b0),.req_addr(imem_req_addr),.req_wdata(32'b0),.req_wstrb(4'b0),
        .rsp_valid(imem_rsp_valid),.rsp_ready(imem_rsp_ready),.rsp_data(imem_rsp_data),
        .rsp_err(imem_rsp_err),.program_status(unused_status),.boot_valid(boot_valid && boot_select==0),.boot_addr(boot_addr),.boot_wdata(boot_wdata),.boot_wstrb(boot_wstrb),.boot_ready(memory_boot_ready[0]));
    // ---------------- 2.0: data memory with engine ports, streaming sequencer, stream IO ----------------
    // The memory regions give the engine ONE A read per cycle (banks are 512-word blocks by high address bits, kept for the
    // 1.0 testbenches). P=4 needs four consecutive-word A reads per cycle, so only P=1 is supported here (G7 DSE C10: P=4
    // computed wrong logits from the first hop). Refuse other values at elaboration instead of computing garbage.
    if (SEQ_P != 1) begin : g_seq_p_unsupported
        $error("fault_v_soc: SEQ_P=%0d unsupported (single engine A port); use SEQ_P=1", SEQ_P);
    end
    wire e_ra_en,e_rb_en,e_w_valid,e_w_ready; wire [13:0] e_ra_addr,e_rb_addr,e_w_addr; wire [31:0] e_ra_data,e_rb_data,e_w_data;
    // engine words 0..4095 -> DMEM region, 4096..5119 -> scratchpad region (region-local index)
    wire ra_sp = e_ra_addr >= 14'd4096, rb_sp = e_rb_addr >= 14'd4096, w_sp = e_w_addr >= 14'd4096;
    // Both regions start on a 4096-word boundary. Out-of-range requests
    // are inhibited by mem_fault before any bank is enabled.
    wire [12:0] ra_loc = {1'b0,e_ra_addr[11:0]}, rb_loc = {1'b0,e_rb_addr[11:0]};
    wire [12:0] w_loc = {1'b0,e_w_addr[11:0]};
    // the write uses port 0 of its bank: only when the A read does not use the same region+bank in this cycle
    wire mem_fault = (e_ra_en && e_ra_addr >= 14'd5120) ||
                     (e_rb_en && e_rb_addr >= 14'd5120) ||
                     (e_w_valid && e_w_addr >= 14'd5120);
    // Word 4096 is bank-aligned. Compare global bank IDs alongside range checks.
    assign e_w_ready = !mem_fault && !(e_ra_en && e_ra_addr[13:9] == e_w_addr[13:9]);
    wire e_w_fire = e_w_valid && e_w_ready;
    logic ra_sp_q, rb_sp_q;
    always_ff @(posedge clk) begin ra_sp_q <= ra_sp; rb_sp_q <= rb_sp; end
    wire [31:0] dm_ra, dm_rb, sp_ra, sp_rb;
    assign e_ra_data = ra_sp_q ? sp_ra : dm_ra;
    assign e_rb_data = rb_sp_q ? sp_rb : dm_rb;
    fv2_mem_region #(.BASE_ADDR(32'h10000000),.WITH_STATUS(1),.RESPONSE_DELAY(DMEM_DELAY)) u_dmem(
        .clk(clk),.rst(rst),.req_valid(ram_req_valid),.req_ready(ram_req_ready),
        .req_write(b_req_write),.req_addr(b_req_addr),.req_wdata(b_req_wdata),.req_wstrb(b_req_wstrb),
        .rsp_valid(ram_rsp_valid),.rsp_ready(ram_rsp_ready),.rsp_data(ram_rsp_data),
        .rsp_err(ram_rsp_err),.program_status(program_status),.boot_valid(boot_valid && boot_select==1),.boot_addr(boot_addr),
        .boot_wdata(boot_wdata),.boot_wstrb(boot_wstrb),.boot_ready(memory_boot_ready[1]),
        .eng_owns(seq_busy),.ra_en(e_ra_en && !mem_fault && !ra_sp),.rb_en(e_rb_en && !mem_fault && !rb_sp),.w_en(e_w_fire && !w_sp),
        .ra_addr(ra_loc),.rb_addr(rb_loc),.w_addr(w_loc),.w_data(e_w_data),.ra_data(dm_ra),.rb_data(dm_rb));
    fv2_mem_region #(.BASE_ADDR(32'h10010000),.WORDS(1024),.RESPONSE_DELAY(DMEM_DELAY)) u_scratch(
        .clk(clk),.rst(rst),.req_valid(sp_req_valid),.req_ready(sp_req_ready),.req_write(b_req_write),.req_addr(b_req_addr),
        .req_wdata(b_req_wdata),.req_wstrb(b_req_wstrb),.rsp_valid(sp_rsp_valid),.rsp_ready(sp_rsp_ready),
        .rsp_data(sp_rsp_data),.rsp_err(sp_rsp_err),.program_status(scratch_unused_status),.boot_valid(boot_valid && boot_select==2),
        .boot_addr(boot_addr),.boot_wdata(boot_wdata),.boot_wstrb(boot_wstrb),.boot_ready(memory_boot_ready[2]),
        .eng_owns(seq_busy),.ra_en(e_ra_en && !mem_fault && ra_sp),.rb_en(e_rb_en && !mem_fault && rb_sp),.w_en(e_w_fire && w_sp),
        .ra_addr(ra_loc),.rb_addr(rb_loc),.w_addr(w_loc),.w_data(e_w_data),.ra_data(sp_ra),.rb_data(sp_rb));
    wire s_cfg_we,s_cmd_valid,s_cancel,s_cert_we,s_err; wire [7:0] s_cfg_addr,s_stat_addr;
    wire [31:0] s_cfg_wdata,s_cert_wdata,s_stat_rdata; wire [1:0] s_cmd_op; wire [3:0] s_cmd_id; wire [15:0] s_cmd_arg,s_cert_addr;
    wire [1:0] irq_ack,seq_irq;
    logic sin_avail,tx_idle,rx_valid; logic [1:0] gpio_chg;
    fv2_seq_mmio #(.W(16),.CERT_EN(SEQ_CERT)) u_seq_mmio(.irq_ack,.clk(clk),.rst(rst),.req_valid(dmem_req_valid && !bus_pending && request_target==5),
        .req_write(dmem_req_write),.req_ready(seq_req_ready),.req_addr(dmem_req_addr),.req_wdata(dmem_req_wdata),
        .req_wstrb(dmem_req_wstrb),.rsp_valid(seq_rsp_valid),.rsp_ready(!rst && bus_pending && selected_target==5 && dmem_rsp_ready),
        .rsp_data(seq_rsp_data),.rsp_err(seq_rsp_err),.cfg_we(s_cfg_we),.cfg_addr(s_cfg_addr),.cfg_wdata(s_cfg_wdata),
        .cmd_valid(s_cmd_valid),.cmd_ready(s_cmd_ready),.cmd_op(s_cmd_op),.cmd_id(s_cmd_id),.cmd_arg(s_cmd_arg),
        .cancel(s_cancel),.cert_we(s_cert_we),.cert_addr(s_cert_addr),.cert_wdata(s_cert_wdata),.stat_addr(s_stat_addr),
        .stat_rdata(s_stat_rdata));
    fv2_seq #(.AW(14),.P(SEQ_P),.W(SEQ_W),.NR(5),.NL(8),.CERT_EN(SEQ_CERT),.CSCHEME(SEQ_CSCHEME),.QD(SEQ_QD)) u_seq(.mem_fault,.irq_ack,.clk(clk),.rst(rst),
        .cfg_we(s_cfg_we),.cfg_addr(s_cfg_addr),.cfg_wdata(s_cfg_wdata),.cmd_valid(s_cmd_valid),.cmd_ready(s_cmd_ready),
        .cmd_op(s_cmd_op),.cmd_id(s_cmd_id),.cmd_arg(s_cmd_arg),.cancel(s_cancel),.cert_we(s_cert_we),
        .cert_addr(s_cert_addr),.cert_wdata(s_cert_wdata),.stat_addr(s_stat_addr),.stat_rdata(s_stat_rdata),
        .busy(seq_busy),.err(s_err),.ra_en(e_ra_en),.ra_addr(e_ra_addr),.ra_data(e_ra_data),.rb_en(e_rb_en),
        .rb_addr(e_rb_addr),.rb_data(e_rb_data),.w_valid(e_w_valid),.w_ready(e_w_ready),.w_addr(e_w_addr),.w_data(e_w_data),
        .irq_flags(seq_irq));
    fv2_stream_io u_sio(.clk(clk),.rst(rst),.req_valid(dmem_req_valid && !bus_pending && request_target==6),
        .req_write(dmem_req_write),.req_ready(sio_req_ready),.req_addr(dmem_req_addr),.req_wdata(dmem_req_wdata),
        .req_wstrb(dmem_req_wstrb),.rsp_valid(sio_rsp_valid),.rsp_ready(!rst && bus_pending && selected_target==6 && dmem_rsp_ready),
        .rsp_data(sio_rsp_data),.rsp_err(sio_rsp_err),.sin_valid(sin_valid),.sin_data(sin_data),.sin_ready(sin_ready),
        .sout_valid(sout_valid),.sout_data(sout_data),.sin_avail(sin_avail));
    fault_v_io #(.UART_CLKS_PER_BIT(UART_CLKS_PER_BIT)) u_io(
        .clk(clk),.rst(rst),.req_valid(io_req_valid),.req_ready(io_req_ready),
        .req_write(dmem_req_write),.req_addr(dmem_req_addr),.req_wdata(dmem_req_wdata),.req_wstrb(dmem_req_wstrb),
        .rsp_valid(io_rsp_valid),.rsp_ready(io_rsp_ready),.rsp_data(io_rsp_data),.rsp_err(io_rsp_err),
        .gpio_in(gpio_in),.gpio_out(gpio_out),.uart_tx(uart_tx),.uart_rx(uart_rx),.tx_idle(tx_idle),.rx_valid(rx_valid),
        .gpio_chg(gpio_chg));
    // PLIC sources (h2t_arch ¡±6.2; 3 and 4 as fixed in the H2T-3 ADR): 1 sequencer done_pending, 2 sequencer sticky
    // error, 3 stream input words available, 4 stream output ready (always 1: the output port has no back-pressure,
    // abi_v1 ¡±4), 5 UART TX idle, 6 UART RX valid, 7 GPIO change flags non-zero, 8 sequencer bus_err.
    wire [8:1] plic_src={seq_irq[1],|gpio_chg,rx_valid,tx_idle,1'b1,sin_avail,s_err,seq_irq[0]};
    h2t_plic u_plic(.clk,.rst,.src(plic_src),.meip,.rdata(plic_data),
        .fire(dmem_req_valid && dmem_req_ready && request_target==8),
        .wr(dmem_req_write),.off(dmem_req_addr[21:0]),.data(dmem_req_wdata));
endmodule
