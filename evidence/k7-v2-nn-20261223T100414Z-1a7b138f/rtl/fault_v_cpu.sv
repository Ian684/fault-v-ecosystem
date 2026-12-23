`timescale 1ns/1ps
module fault_v_cpu (
    input logic clk, rst,
    input logic msip, mtip, meip, reject_data,
    input logic [63:0] mtime,
    output logic trap_seen,
    output logic [31:0] trap_cause,
    output logic imem_req_valid,
    input logic imem_req_ready,
    output logic [31:0] imem_req_addr,
    input logic imem_rsp_valid, imem_rsp_err,
    input logic [31:0] imem_rsp_data,
    output logic imem_rsp_ready,
    // Data request/response interface: aligned word data with byte strobes.
    output logic dmem_req_valid,
    input logic dmem_req_ready,
    output logic dmem_req_write,
    output logic [31:0] dmem_req_addr,dmem_req_wdata,
    output logic [3:0] dmem_req_wstrb,
    input logic dmem_rsp_valid,dmem_rsp_err,
    input logic [31:0] dmem_rsp_data,
    output logic dmem_rsp_ready,
    output logic halted,
    output fault_v_pkg::halt_cause_t halt_cause,
    output logic [31:0] fault_pc,fault_addr,pc,
    output fault_v_pkg::cpu_state_t state,
    // Combinational commit trace, sampled at the same rising edge as writeback.
    // These are project-specific signals, not a full RVFI implementation.
    output logic retire_valid,retire_rd_we,
    output logic [31:0] retire_pc,retire_instruction,retire_rd_data,
    output logic [4:0] retire_rd_addr
);
    import fault_v_pkg::*;
    logic [31:0] ir,instr_pc,a_reg,b_reg,aluout,mdr;
    logic [31:0] custom_result, custom_rsp_result,custom_acc;
    logic custom_acc_we,custom_accumulate;
    logic [4:0] rf_rs2_addr;
    custom_op_t custom_op;
    logic custom_req_valid,custom_req_ready,custom_rsp_valid,custom_rsp_ready,custom_result_we;
    logic [31:0] rs1_data,rs2_data,imm,alu_a,alu_b,alu_result,pc_next;
    logic [4:0] rs1_addr,rs2_addr,rd_addr;
    instr_class_t instr_class;
    alu_op_t alu_op;
    imm_sel_t imm_sel;
    alu_src_a_t alu_src_a;
    alu_src_b_t alu_src_b;
    branch_op_t branch_op;
    mem_size_t mem_size;
    wb_sel_t wb_sel;
    pc_sel_t pc_sel;
    logic load_unsigned,rd_write,decode_illegal,core_illegal;
    logic ir_we,instr_pc_we,ab_we,aluout_we,branch_taken_we,mdr_we,reg_we,pc_we;
    logic instr_done,mem_pending,branch_taken,branch_condition;
    logic [31:0] wb_data,load_result,store_wdata;
    logic [3:0] store_wstrb;

    // H2T-2: RV32M divide (funct7 = 1, funct3 4-7). The shared H2 decoder marks it illegal and clears its controls, so
    // the H2T core restores the two it needs (ALU class, rd write); operands come from rs1/rs2 through a_reg/b_reg and the
    // result replaces aluout (wb_sel stays WB_ALU, the decoder's cleared value).
    wire is_div = ir[6:0]==7'h33 && ir[31:25]==7'h01 && ir[14];
    instr_class_t dec_class;
    logic dec_rd_write;
    assign instr_class = is_div ? IC_ALU : dec_class;
    assign rd_write = is_div || dec_rd_write;
    decoder u_decoder(.instruction(ir),.rs1_addr(rs1_addr),.rs2_addr(rs2_addr),.rd_addr(rd_addr),
        .instr_class(dec_class),.alu_op(alu_op),.imm_sel(imm_sel),
        .alu_src_a(alu_src_a),.alu_src_b(alu_src_b),.branch_op(branch_op),
        .mem_size(mem_size),.load_unsigned(load_unsigned),.rd_write(dec_rd_write),
        .wb_sel(wb_sel),.custom_op(custom_op),.illegal(decode_illegal));
    wire csr = ir[6:0]==7'h73 && ir[13:12]!=0;
    wire mret = ir==32'h30200073;
    wire wfi = ir==32'h10500073;
    logic priv_m, data_m, tw, pmp_fetch_ok, pmp_data_ok, div_busy, div_done;
    logic [16*8-1:0] pmp_cfg;
    logic [16*32-1:0] pmp_addr;
    logic [31:0] div_result;
    logic halt_event, interrupt_event, halt_mode, wake, irq, csr_illegal;
    halt_cause_t event_cause;
    logic [31:0] event_pc, event_addr, tval, mtvec, mepc, csr_data, cause;
    wire trap = halt_event && !halt_mode;
    assign core_illegal = csr ? csr_illegal :
        (decode_illegal && !mret && !wfi && !is_div) || (mret && !priv_m) || (wfi && !priv_m && tw);

    // CSR instructions commit only in decode. Avoid routing the full FSM
    // retirement mux back into every CSR and counter write enable.
    wire csr_commit = !rst && state==ST_DECODE && csr && !csr_illegal;
    h2t_csr u_csr(.clk,.rst,.msip,.mtip,.meip,.mtime,.ir,.rs1_data,.csr_commit,.mret,
        .instr_done,.trap,.interrupt_event,.event_cause,.event_pc,.tval,
        .halt_mode,.wake,.irq,.csr_illegal,.csr_data,.mtvec,.mepc,.cause,
        .priv_m,.data_m,.tw,.pmp_cfg,.pmp_addr);
    // PMP (§7), one checker: fetch (ST_FETCH) as the current mode, loads/stores (ST_MEM_CHECK) as the effective mode
    // (MPRV); misaligned data accesses fault before the PMP result is used.
    // Select the next check address on the same edge as PC or ALUOut.
    // Every return to fetch writes PC (including trap entry). A stalled
    // fetch holds it. Only ST_ADDR_EXEC enters ST_MEM_CHECK.
    logic [31:2] pmp_word;
    logic [2:0] pmp_perm;
    always_ff @(posedge clk) begin
        if (rst) begin pmp_word<=0; pmp_perm<=3'b100; end
        else if (pc_we) begin pmp_word<=pc_next[31:2]; pmp_perm<=3'b100; end
        else if (state==ST_ADDR_EXEC) begin
            pmp_word<=alu_result[31:2];
            pmp_perm<=instr_class==IC_STORE ? 3'b010 : 3'b001;
        end
    end
    logic pmp_ok;
    h2t_pmp u_pmp(.cfg(pmp_cfg),.addr(pmp_addr),.a(pmp_word),
        .m_mode(pmp_perm[2] ? priv_m : data_m),.perm(pmp_perm),
        .ok(pmp_ok));
    assign pmp_fetch_ok = pmp_ok;
    assign pmp_data_ok = pmp_ok;
    h2t_div u_div(.clk,.rst,.start(state==ST_ALU_EXEC && is_div && !div_busy && !div_done),.op(ir[13:12]),
        .a(a_reg),.b(b_reg),.busy(div_busy),.done(div_done),.result(div_result));
    always_ff @(posedge clk) begin
        if (rst) begin trap_seen<=0; trap_cause<=0; end
        else if (trap) begin trap_seen<=1; trap_cause<=cause; end
    end
    // G4 (ADR-0019): one 33x33 signed multiplier on registered operands, two product register stages (DSP pipeline);
    // the FSM spends ST_MUL_A..C before ST_ALU_EXEC so no combinational multiply reaches aluout.
    wire is_mul = alu_op inside {ALU_MUL, ALU_MULH, ALU_MULHSU, ALU_MULHU};
    wire mul_sa = alu_op==ALU_MULH || alu_op==ALU_MULHSU, mul_sb = alu_op==ALU_MULH;
    logic signed [32:0] mul_a_q, mul_b_q;
    logic signed [65:0] mul_p1, mul_p2;
    always_ff @(posedge clk) begin
        mul_a_q <= {mul_sa & a_reg[31], a_reg}; mul_b_q <= {mul_sb & b_reg[31], b_reg};
        mul_p1 <= mul_a_q * mul_b_q; mul_p2 <= mul_p1;
    end
`ifdef RISCV_FORMAL_ALTOPS
    // riscv-formal alternative arithmetic (insns/insn_mul*.v), as h2t_div.sv does for DIV/REM: same FSM path and
    // latency, result (rs1 +/- rs2) ^ mask, so BMC checks control, operand routing and write-back. The products themselves
    // are covered by the ISA random differential and the arch M suite. FV_MUTANT_MUL flips bit 0 (non-vacuity mutant).
    wire [31:0] mul_alt = (alu_op==ALU_MUL    ? (a_reg + b_reg) ^ 32'h5876063e :
                           alu_op==ALU_MULH   ? (a_reg + b_reg) ^ 32'hf6583fb7 :
                           alu_op==ALU_MULHSU ? (a_reg - b_reg) ^ 32'hecfbe137 :
                                                (a_reg + b_reg) ^ 32'h949ce5e8)
`ifdef FV_MUTANT_MUL
                          ^ 32'd1
`endif
                          ;
`endif
    assign custom_accumulate=(custom_op==CUSTOM_DOT4ACC || custom_op==CUSTOM_MAC16);
    assign rf_rs2_addr=(state==ST_CUSTOM_ACC_READ)?rd_addr:rs2_addr;

    control_fsm u_control(.csr,.mret,.wfi,.wake,.irq,.halt_mode,.reject_data,.ir,
        .div_wait(is_div && !div_done),.pmp_fetch_ok,.pmp_data_ok,
        .halt_event,.interrupt_event,.event_cause,.event_pc,.event_addr,.tval,.clk(clk),.rst(rst),.instr_class(instr_class),
        .illegal(core_illegal),.rd_write(rd_write),.mem_size(mem_size),
        .custom_accumulate(custom_accumulate),.is_mul(is_mul),.custom_acc_we(custom_acc_we),
        .custom_req_valid(custom_req_valid),.custom_req_ready(custom_req_ready),
        .custom_rsp_valid(custom_rsp_valid),.custom_rsp_ready(custom_rsp_ready),.custom_result_we(custom_result_we),
        .pc(pc),.instr_pc(instr_pc),.mem_addr(aluout),.target_addr(aluout),.branch_taken(branch_taken),
        .imem_req_valid(imem_req_valid),.imem_req_ready(imem_req_ready),.imem_req_addr(imem_req_addr),
        .imem_rsp_valid(imem_rsp_valid),.imem_rsp_err(imem_rsp_err),.imem_rsp_ready(imem_rsp_ready),
        .dmem_req_valid(dmem_req_valid),.dmem_req_ready(dmem_req_ready),
        .dmem_req_write(dmem_req_write),.dmem_req_addr(dmem_req_addr),
        .dmem_rsp_valid(dmem_rsp_valid),.dmem_rsp_err(dmem_rsp_err),.dmem_rsp_ready(dmem_rsp_ready),
        .ir_we(ir_we),.instr_pc_we(instr_pc_we),.ab_we(ab_we),.aluout_we(aluout_we),
        .branch_taken_we(branch_taken_we),.mdr_we(mdr_we),.reg_we(reg_we),.pc_we(pc_we),
        .pc_sel(pc_sel),.instr_done(instr_done),.state(state),.mem_pending(mem_pending),
        .halted(halted),.halt_cause(halt_cause),.fault_pc(fault_pc),.fault_addr(fault_addr));
    custom_exec u_custom(.clk(clk),.rst(rst),.req_valid(custom_req_valid),.req_ready(custom_req_ready),
        .req_op(custom_op),.req_a(a_reg),.req_b(b_reg),.req_acc(custom_acc),.rsp_valid(custom_rsp_valid),
        .rsp_ready(custom_rsp_ready),.rsp_result(custom_rsp_result));
    regfile u_regfile(.clk(clk),.rst(rst),.rs1_addr(rs1_addr),.rs2_addr(rf_rs2_addr),
        .rs1_data(rs1_data),.rs2_data(rs2_data),.rd_we(reg_we),.rd_addr(rd_addr),.rd_data(wb_data));
    imm_gen u_imm(.instruction(ir),.imm_sel(imm_sel),.imm(imm));
    alu u_alu(.a(alu_a),.b(alu_b),.alu_op(alu_op),.result(alu_result));
    pc_reg u_pc(.clk(clk),.rst(rst),.pc_we(pc_we),.pc_next(pc_next),.pc(pc));

    branch_compare u_branch(.a(a_reg),.b(b_reg),.branch_op(branch_op),.taken(branch_condition));
    load_extract u_load(.word_data(mdr),.byte_offset(aluout[1:0]),.mem_size(mem_size),
        .load_unsigned(load_unsigned),.result(load_result));
    // Capture store controls with the operands before ST_ADDR_EXEC.
    // Preflight and bus issue use the same controls through retirement.
    logic store_q;
    mem_size_t store_size_q;
    always_ff @(posedge clk) begin
        if (rst) begin store_q<=0; store_size_q<=MEM_WORD; end
        else if (ab_we) begin store_q<=instr_class==IC_STORE; store_size_q<=mem_size; end
    end
    store_align u_store(.data(b_reg),.byte_offset(aluout[1:0]),.mem_size(store_size_q),
        .wdata(store_wdata),.wstrb(store_wstrb));
    always_comb begin
        if (csr) wb_data=csr_data;
        else case (wb_sel)
            WB_PC4: wb_data=instr_pc+32'd4;
            WB_LOAD: wb_data=load_result;
            WB_CUSTOM: wb_data=custom_result;
            default: wb_data=aluout;
        endcase
    end
    always_comb begin
        case (alu_src_a)
            ALU_A_REG: alu_a=a_reg;
            ALU_A_PC: alu_a=instr_pc;
            default: alu_a=32'b0;
        endcase
        alu_b=(alu_src_b==ALU_B_REG)?b_reg:imm;
        pc_next=instr_pc+32'd4;
        if (trap) pc_next=mtvec;
        else if (mret) pc_next=mepc;
        else if (pc_sel==PC_TARGET) pc_next=aluout;
    end
    always_ff @(posedge clk) begin
        if (rst) begin ir<=0; instr_pc<=0; a_reg<=0; b_reg<=0; aluout<=0; branch_taken<=0; mdr<=0; custom_result<=0; custom_acc<=0; end
        else begin
            if (ir_we) ir<=imem_rsp_data;
            if (instr_pc_we) instr_pc<=pc;
            if (ab_we) begin a_reg<=rs1_data; b_reg<=rs2_data; end
            if (aluout_we) begin
                if (instr_class==IC_JALR) aluout<={alu_result[31:1],1'b0};
                else if (is_div) aluout<=div_result;
`ifdef RISCV_FORMAL_ALTOPS
                else if (is_mul) aluout<=mul_alt;
`else
                else if (is_mul) aluout<=(alu_op==ALU_MUL)?mul_p2[31:0]:mul_p2[63:32];
`endif
                else aluout<=alu_result;
            end
            if (branch_taken_we) branch_taken<=branch_condition;
            if (mdr_we) mdr<=dmem_rsp_data;
            if (custom_result_we) custom_result<=custom_rsp_result;
            if(custom_acc_we)custom_acc<=rs2_data;
        end
    end
    assign dmem_req_wdata=store_q?store_wdata:32'b0;
    assign dmem_req_wstrb=store_q?store_wstrb:4'b0;
    assign retire_valid=instr_done;
    assign retire_pc=instr_pc;
    assign retire_instruction=ir;
    assign retire_rd_we=instr_done && reg_we && (rd_addr!=0);
    assign retire_rd_addr=retire_rd_we?rd_addr:5'b0;
    assign retire_rd_data=retire_rd_we?wb_data:32'b0;
endmodule
