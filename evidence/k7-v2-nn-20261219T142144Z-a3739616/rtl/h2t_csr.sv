`timescale 1ns/1ps
// H2T CSR file (spec h2t_arch §3-§5, §7). H2T-1: M-mode CSRs, counters, mfvhalt. H2T-2: U-mode (privilege, MPP/MPRV/TW,
// CSR privilege and mcounteren rules, ecall cause 8/11), PMP CSRs (pmpcfg0-3, pmpaddr0-15 with lock rules).
module h2t_csr (
    input logic clk,rst,msip,mtip,meip,
    input logic [63:0] mtime,
    input logic [31:0] ir,rs1_data,
    input logic csr_commit,mret,instr_done,trap,interrupt_event,
    input fault_v_pkg::halt_cause_t event_cause,
    input logic [31:0] event_pc,tval,
    output logic halt_mode,wake,irq,csr_illegal,
    output logic [31:0] csr_data,mtvec,mepc,cause,
    // H2T-2
    output logic priv_m,              // current mode is M (else U)
    output logic data_m,              // effective mode for loads/stores (MPRV with MPP = U checks as U)
    output logic tw,
    output logic [16*8-1:0] pmp_cfg,
    output logic [16*32-1:0] pmp_addr
);
    import fault_v_pkg::*;
    logic [31:0] mie,mcounteren,mscratch,mcause,mtval;
    logic mstatus_mie,mstatus_mpie,mstatus_mprv;
    logic [1:0] mstatus_mpp;
    logic [63:0] mcycle,minstret;
    wire [31:0] mstatus = {10'b0,tw,3'b0,mstatus_mprv,4'b0,mstatus_mpp,3'b0,mstatus_mpie,3'b0,mstatus_mie,3'b0};
    wire [31:0] mip = {20'b0,meip,3'b0,mtip,3'b0,msip,3'b0};
    wire [31:0] pending = mip & mie;
    assign wake = |pending;
    // U-mode: interrupts always enabled (no lower mode); M-mode: when MIE = 1.
    assign irq = !halt_mode && (!priv_m || mstatus_mie) && wake;
    assign data_m = priv_m && !(mstatus_mprv && mstatus_mpp==2'b00);
    always_comb begin
        case (event_cause)
            HALT_INSTR_ALIGN: cause=0;
            HALT_FETCH_ACCESS: cause=1;
            HALT_ILLEGAL: cause=2;
            HALT_EBREAK: cause=3;
            HALT_LOAD_ALIGN: cause=4;
            HALT_LOAD_ACCESS: cause=5;
            HALT_STORE_ALIGN: cause=6;
            HALT_STORE_ACCESS: cause=7;
            HALT_ECALL: cause=priv_m ? 11 : 8;
            default: cause=0;
        endcase
        if (interrupt_event)
            cause=pending[11] ? 32'h8000000b : pending[3] ? 32'h80000003 : 32'h80000007;
    end

    wire [11:0] addr = ir[31:20];
    wire [31:0] operand = ir[14] ? {27'b0,ir[19:15]} : rs1_data;
    wire writing = ir[13:12]==1 || ir[19:15]!=0;
    wire write_en = csr_commit && writing;
    wire cycle_write = write_en && (addr==12'hb00 || addr==12'hb80);
    wire inst_write = write_en && (addr==12'hb02 || addr==12'hb82);
    // Preserve the just-written snapshot for the immediately following instruction.
    // The physical counter continues ticking throughout fetch and WFI.
    logic forward_cycle;
    logic [63:0] snapshot;
    wire [63:0] visible_cycle = forward_cycle ? snapshot : mcycle;
    wire pmpcfg_hit = addr[11:2]==10'b0011_1010_00;          // 0x3A0-0x3A3
    wire pmpaddr_hit = addr[11:4]==8'h3b;                     // 0x3B0-0x3BF
    wire [31:0] cfg_word = pmp_cfg[32*addr[1:0] +: 32];
    logic implemented;
    always_comb begin
        implemented=1;
        case (addr)
            12'hf13: csr_data=32'h00020001;
            12'h300: csr_data=mstatus;
            12'h301: csr_data=32'h40901100;
            12'h304: csr_data=mie;
            12'h305: csr_data=mtvec;
            12'h306: csr_data=mcounteren;
            12'h340: csr_data=mscratch;
            12'h341: csr_data=mepc;
            12'h342: csr_data=mcause;
            12'h343: csr_data=mtval;
            12'h344: csr_data=mip;
            12'h7c0: csr_data={31'b0,halt_mode};
            12'hb00,12'hc00: csr_data=visible_cycle[31:0];
            12'hb80,12'hc80: csr_data=visible_cycle[63:32];
            12'hb02,12'hc02: csr_data=minstret[31:0];
            12'hb82,12'hc82: csr_data=minstret[63:32];
            12'hc01: csr_data=mtime[31:0];
            12'hc81: csr_data=mtime[63:32];
            12'hf11,12'hf12,12'hf14,12'hf15,12'h310,12'h30a,12'h31a,12'h320: csr_data=0;
            default: begin
                csr_data = pmpcfg_hit ? cfg_word : pmpaddr_hit ? pmp_addr[32*addr[3:0] +: 32] : 0;
                implemented = pmpcfg_hit || pmpaddr_hit || (addr>=12'h323 && addr<=12'h33f) ||
                    ((addr[11:8]==11 || addr[11:8]==12) && addr[6:5]==0 && addr[4:0]>=3);
            end
        endcase
    end
    // Privilege (address bits [9:8] above the current mode) and, in U-mode, the mcounteren gate of the user counters
    // 0xC00-0xC1F / 0xC80-0xC9F (bits above IR read 0, so hpmcounters are illegal in U-mode).
    wire priv_low = !priv_m && addr[9:8]!=0;
    wire user_counter = addr[11:8]==4'hc && addr[6:5]==0;
    wire counter_off = !priv_m && user_counter && !(addr[4:0]<3 && mcounteren[addr[1:0]]);
    assign csr_illegal = !implemented || (writing && addr[11:10]==3) || priv_low || counter_off;
    wire [31:0] raw = ir[13:12]==2 ? csr_data | operand :
                      ir[13:12]==3 ? csr_data & ~operand : operand;
    logic [31:0] new_value;
    always_comb begin
        case (addr)
            12'h300: new_value={10'b0,raw[21],3'b0,raw[17],4'b0,
                                (raw[12:11]==2'b00 || raw[12:11]==2'b11) ? raw[12:11] : mstatus_mpp,
                                3'b0,raw[7],3'b0,raw[3],3'b0};
            12'h304: new_value=raw & 32'h888;
            12'h305,12'h341: new_value={raw[31:2],2'b0};
            12'h306: new_value=raw & 7;
            12'h342: new_value=raw & 32'h8000000f;
            12'h7c0: new_value=raw & 1;
            12'h340,12'h343,12'hb00,12'hb80,12'hb02,12'hb82: new_value=raw;
            default: new_value=pmpaddr_hit ? raw : pmpcfg_hit ? raw : csr_data;
        endcase
    end
    // PMP write rules (§7): bits [6:5] read 0; R = 0 with W = 1 stores W = 0; locked entries ignore writes to cfg and
    // pmpaddr; the pmpaddr below a locked TOR entry is also protected.
    function automatic logic [7:0] cfg_legal(input logic [7:0] v);
        logic [7:0] c;
        c = v & 8'h9f;
        if (!c[0] && c[1]) c[1] = 0;
        return c;
    endfunction
    wire addr_locked = pmp_cfg[8*addr[3:0] + 7] ||
        (addr[3:0] != 15 && pmp_cfg[8*(addr[3:0]+1) + 7] && pmp_cfg[8*(addr[3:0]+1) + 3 +: 2] == 2'd1);
    // Value the CSR holds after the write (PMP legalisation and locks applied); also the retirement-trace value.
    logic [31:0] written_value;
    always_comb begin
        written_value = new_value;
        if (pmpcfg_hit)
            for (int j = 0; j < 4; j++)
                written_value[8*j +: 8] = cfg_word[8*j+7] ? cfg_word[8*j +: 8] : cfg_legal(new_value[8*j +: 8]);
        if (pmpaddr_hit && addr_locked) written_value = csr_data;
    end
    wire [63:0] written_cycle = addr[7] ? {raw,mcycle[31:0]} : {mcycle[63:32],raw};
    // Trap-entry and mret values of mstatus, also used by the retirement trace.
    wire [31:0] entry_status = {14'b0,mstatus_mprv,4'b0,priv_m ? 2'b11 : 2'b00,3'b0,mstatus_mie,7'b0} | {10'b0,tw,21'b0};
    wire ret_to_u = mstatus_mpp==2'b00;
    wire [31:0] return_status = {10'b0,tw,3'b0,mstatus_mprv && !ret_to_u,4'b0,2'b00,3'b0,1'b1,3'b0,mstatus_mpie,3'b0};
    always_ff @(posedge clk) begin
        if (rst) begin
            halt_mode<=1; priv_m<=1; mstatus_mie<=0; mstatus_mpie<=0; mstatus_mpp<=2'b11; mstatus_mprv<=0; tw<=0;
            mie<=0; mtvec<=0; mcounteren<=0;
            mscratch<=0; mepc<=0; mcause<=0; mtval<=0;
            mcycle<=0; minstret<=0; forward_cycle<=0; snapshot<=0;
            pmp_cfg<=0; pmp_addr<=0;
        end else begin
            mcycle<=cycle_write ? written_cycle : mcycle+1;
            if (cycle_write) snapshot<=written_cycle;
            if (instr_done || trap) forward_cycle<=cycle_write;
            if (inst_write) minstret<=addr[7] ? {raw,minstret[31:0]} : {minstret[63:32],raw};
            else if (instr_done) minstret<=minstret+1;
            // CSR commit excludes trap and MRET. Keep trap off unrelated enables.
            if (write_en) begin
                case (addr)
                    12'h300: begin
                        mstatus_mie<=new_value[3]; mstatus_mpie<=new_value[7]; mstatus_mpp<=new_value[12:11];
                        mstatus_mprv<=new_value[17]; tw<=new_value[21];
                    end
                    12'h304: mie<=new_value;
                    12'h305: mtvec<=new_value;
                    12'h306: mcounteren<=new_value;
                    12'h340: mscratch<=new_value;
                    12'h341: mepc<=new_value;
                    12'h342: mcause<=new_value;
                    12'h343: mtval<=new_value;
                    12'h7c0: halt_mode<=new_value[0];
                    default: ;
                endcase
                if (pmpcfg_hit) pmp_cfg[32*addr[1:0] +: 32] <= written_value;
                if (pmpaddr_hit) pmp_addr[32*addr[3:0] +: 32] <= written_value;
            end
            if (trap) begin
                mepc<=event_pc; mcause<=cause; mtval<=tval;
                mstatus_mpie<=mstatus_mie; mstatus_mie<=0; mstatus_mpp<=priv_m ? 2'b11 : 2'b00; priv_m<=1;
            end else if (instr_done && mret) begin
                priv_m<=!ret_to_u; mstatus_mie<=mstatus_mpie; mstatus_mpie<=1; mstatus_mpp<=2'b00;
                if (ret_to_u) mstatus_mprv<=0;
            end
        end
    end
endmodule
